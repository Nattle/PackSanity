#!/usr/bin/env python3
"""Integration regression set, including assertions that must fail rather than silently pass."""
import json
import struct
import zlib
import os
from pathlib import Path
import subprocess
import shutil
import sys
import tarfile
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SIGNAL_PACK = ROOT / 'tests/fixtures/signal-station'
SIGNAL_WORLD = ROOT / 'tests/fixtures/signal_station'
RELAY_TOWER_WORLD = ROOT / 'tests/fixtures/relay_tower'
SCENARIOS = ROOT / 'tests/scenarios'


class PublishReleaseTest(unittest.TestCase):
    def setUp(self):
        import contextlib
        import io
        from types import SimpleNamespace
        from unittest import mock
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        with mock.patch.object(sys, "path", [str(ROOT / "tools"), *sys.path]):
            import publish_release as publisher
        self.publisher = publisher
        self.args = SimpleNamespace(version="0.2.0", reuse=True, draft=False, yes=True, dry_run=False)
        self.commit = "a" * 40
        self.head = "b" * 40
        self.ref = ""
        self.release = None
        self.calls = []
        self.uploads = {}
        self.corrupt = False
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.dist = Path(temp) / "dist"
        self.linux = Path(temp) / "linux"
        self.bundle(self.dist, ["maven", "ios", "lua-darwin-aarch64"])
        self.enterContext(mock.patch.multiple(
            publisher, DIST=self.dist, LINUX=self.linux, source_digest=lambda sha: sha,
            working_tree_digest=lambda: self.head, run=self.run_command, output=self.output,
            configure_release_jdk=lambda: None, release_info=lambda tag: self.release))
        self.enterContext(mock.patch.object(shutil, "which", return_value="gh"))
        self.enterContext(mock.patch.object(publisher.time, "sleep"))

    def bundle(self, directory, targets):
        directory.mkdir(exist_ok=True)
        entries = []
        for target in targets:
            path = directory / f"packsanity-0.2.0-{target}.tar.gz"
            path.write_text(target)
            entries.append({"file": path.name, "sha256": self.publisher.sha256(path)})
        (directory / "manifest.json").write_text(json.dumps({
            "sourceBaseCommit": self.commit, "sourceTreeSha256": self.commit,
            "version": "0.2.0", "artifacts": entries,
        }))

    def output(self, *cmd):
        if cmd[:2] == ("git", "rev-parse"):
            return self.head
        if cmd[:2] == ("git", "ls-remote"):
            return self.ref
        if cmd[:2] == ("git", "remote"):
            return "git@github.com:Nattle/PackSanity.git"
        if cmd[:2] == ("gh", "repo"):
            return "Nattle/PackSanity"
        if cmd[:3] == ("gh", "run", "list"):
            return json.dumps([{"databaseId": 42, "headBranch": "v0.2.0"}] if self.dispatched else [])
        self.fail(cmd)

    dispatched = False

    def run_command(self, *cmd):
        self.calls.append(cmd)
        if cmd[:3] == ("gh", "workflow", "run"):
            self.assertIn("target=linux-host", cmd)
            self.assertIn("v0.2.0", cmd)
            self.dispatched = True
        if cmd[:3] == ("gh", "run", "download"):
            self.bundle(Path(cmd[-1]), ["lua-linux-x86_64"])
        if cmd[:3] == ("gh", "release", "create"):
            self.assertIn("--draft", cmd)
            self.release = {"isDraft": True, "assets": [], "url": "test-url"}
        if cmd[:3] == ("gh", "release", "upload"):
            self.uploads = {path.name: path for path in cmd[4:-1]}
        if cmd[:3] == ("gh", "release", "download"):
            for name, path in self.uploads.items():
                shutil.copyfile(path, Path(cmd[-1]) / name)
            if self.corrupt:
                (Path(cmd[-1]) / "manifest.json").write_text("bad upload")
        if cmd[:3] == ("gh", "release", "edit"):
            self.assertIn("--draft=false", cmd)
            self.release["isDraft"] = False

    def test_build_only_and_host_only_never_contact_github(self):
        from unittest import mock
        for mode in ("--build-only", "--host-only"):
            with self.subTest(mode=mode), mock.patch.object(sys, "argv", ["release.sh", "--tag", "v0.2.0", mode]):
                self.calls.clear()
                self.publisher.main()
                self.assertEqual(len(self.calls), 1)
                self.assertEqual(self.calls[0][:5], (sys.executable, "tools/build_release.py", "--verify",
                                                     "--version", "0.2.0"))
                self.assertEqual("--host-only" in self.calls[0], mode == "--host-only")

    def test_default_builds_locally_before_pushing_the_tag(self):
        self.commit = self.head
        self.args.reuse = False
        self.bundle(self.dist, ["maven", "ios", "lua-darwin-aarch64"])
        self.publisher.publish(self.args)
        self.assertEqual(self.calls[0], (sys.executable, "tools/build_release.py", "--verify", "--version", "0.2.0"))
        self.assertEqual(self.calls[1], ("git", "push", "origin", self.head + ":refs/tags/v0.2.0"))
        self.assertFalse(self.release["isDraft"])

    def test_reuse_tags_original_commit_and_publishes_verified_assets(self):
        self.publisher.publish(self.args)
        self.assertIn(("git", "push", "origin", self.commit + ":refs/tags/v0.2.0"), self.calls)
        self.assertTrue(self.dispatched)
        self.assertEqual(len(self.uploads), 6)
        self.assertIn("manifest-linux.json", self.uploads)
        self.assertFalse(self.release["isDraft"])
        self.assertFalse(any("tools/build_release.py" in cmd for cmd in self.calls))

    def test_local_linux_retry_keeps_draft_without_workflow_or_retagging(self):
        self.bundle(self.linux, ["lua-linux-x86_64"])
        self.ref = self.commit + "\trefs/tags/v0.2.0"
        self.args.draft = True
        self.release = {"isDraft": True, "assets": [{"name": "manifest.json"}], "url": "test-url"}
        self.publisher.publish(self.args)
        self.assertFalse(self.dispatched)
        self.assertFalse(any(cmd[:2] == ("git", "push") or cmd[:3] == ("gh", "release", "create")
                             for cmd in self.calls))
        self.assertTrue(self.release["isDraft"])

    def test_bad_upload_leaves_draft(self):
        self.corrupt = True
        with self.assertRaisesRegex(ValueError, "Downloaded assets"):
            self.publisher.publish(self.args)
        self.assertTrue(self.release["isDraft"])

    def test_rejects_wrong_tag_published_release_and_corrupt_input(self):
        self.ref = self.head + "\trefs/tags/v0.2.0"
        with self.assertRaisesRegex(ValueError, "different commit"):
            self.publisher.publish(self.args)
        self.release = {"isDraft": False}
        with self.assertRaisesRegex(ValueError, "already published"):
            self.publisher.publish(self.args)
        (self.dist / "packsanity-0.2.0-ios.tar.gz").write_text("wrong")
        with self.assertRaisesRegex(ValueError, "Checksum mismatch"):
            self.publisher.publish(self.args)
        self.assertTrue(all(cmd[:2] == ("git", "merge-base") for cmd in self.calls))


class ReleaseJdkTest(unittest.TestCase):
    def test_macos_replaces_runtime_missing_jni_headers_and_keeps_valid_home(self):
        import runpy
        from unittest import mock
        configure = runpy.run_path(str(ROOT / "tools/build_release.py"))["configure_release_jdk"]
        with (tempfile.TemporaryDirectory() as temp, mock.patch.dict(os.environ),
              mock.patch.object(sys, "platform", "darwin"), mock.patch.object(subprocess, "run") as run,
              mock.patch.object(shutil, "which", return_value="/opt/homebrew/bin/brew")):
            runtime = Path(temp) / "Android Studio.app/Contents/jbr/Contents/Home"
            prefix = Path(temp) / "Homebrew JDK"
            jdk = prefix / "libexec/openjdk.jdk/Contents/Home"
            for home in (runtime, jdk):
                (home / "bin").mkdir(parents=True)
                (home / "bin/java").touch()
                (home / "bin/javac").touch()
            (jdk / "include").mkdir()
            (jdk / "include/jni.h").touch()
            os.environ["JAVA_HOME"] = str(runtime)
            run.side_effect = [subprocess.CompletedProcess([], 0, stdout=str(path) + "\n")
                               for path in (runtime, prefix)]
            configure()
            self.assertEqual(os.environ["JAVA_HOME"], str(jdk))
            self.assertEqual(os.environ["PATH"].split(os.pathsep)[0], str(jdk / "bin"))
            self.assertEqual([call.args[0] for call in run.call_args_list],
                             [["/usr/libexec/java_home", "-F", "-v", "21"], ["brew", "--prefix", "openjdk@21"]])
            run.reset_mock()
            configure()
            run.assert_not_called()


class ReleaseHostTest(unittest.TestCase):
    def test_release_setup_refreshes_cached_meson_options(self):
        import runpy
        configure = runpy.run_path(str(ROOT / "tools/build_release.py"))["configure_host"]
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "source"
            build = Path(temp) / "host-meson"
            source.mkdir()
            # A language-free project exercises option discovery without compiling the host.
            (source / "meson.build").write_text("project('release-probe', meson_version: '>=1.3.0')\n")
            options = source / "meson.options"
            current = (ROOT / "meson.options").read_text()
            options.write_text("".join(line for line in current.splitlines(True) if "release_version" not in line))
            subprocess.run(["meson", "setup", build, source], check=True, stdout=subprocess.DEVNULL)
            options.write_text(current)
            configure(source, build, "0.2.0")
            configured = json.loads((build / "meson-info/intro-buildoptions.json").read_text())
            values = {entry["name"]: entry["value"] for entry in configured}
            self.assertEqual(values["release_version"], "0.2.0")


class ReleaseArchiveTest(unittest.TestCase):
    def test_completion_reports_local_files_and_actual_verification_status(self):
        import contextlib
        import io
        import runpy
        report = runpy.run_path(str(ROOT / "tools/build_release.py"))["report_release"]
        with tempfile.TemporaryDirectory() as temp:
            dist = Path(temp)
            (dist / "manifest.json").write_text(json.dumps({
                "version": "0.2.0", "sourceBaseCommit": "abc123",
                "artifacts": [{"file": "host.tar.gz"}],
            }))
            for verified in (True, False):
                with self.subTest(verified=verified), contextlib.redirect_stdout(io.StringIO()) as stream:
                    report(dist, verified)
                    summary = stream.getvalue()
                    for value in ("0.2.0", "abc123", str(dist), "host.tar.gz", "manifest.json", "Local build complete"):
                        self.assertIn(value, summary)
                    self.assertEqual("verification passed" in summary, verified)
                    self.assertEqual("verification was skipped" in summary, not verified)


    def test_bundle_omits_finder_metadata_at_every_depth(self):
        import runpy
        archive = runpy.run_path(str(ROOT / "tools/build_release.py"))["archive"]
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "ios"
            include = source / "include"
            include.mkdir(parents=True)
            for path in (source / ".DS_Store", include / ".DS_Store", include / "._header.h",
                         include / "header.h", include / "_helper.h"):
                path.touch()
            target = Path(temp) / "ios.tar.gz"
            archive(source, target)
            with tarfile.open(target) as bundle:
                self.assertCountEqual(bundle.getnames(), ["include", "include/header.h", "include/_helper.h"])


class LoadingIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        built = subprocess.run([str(ROOT/'test-pack.sh'), str(ROOT/'tests/fixtures/minimal'), '--json'],
                               capture_output=True, text=True, timeout=300)
        if built.returncode:
            raise RuntimeError(built.stderr[-4000:])
        if json.loads(built.stdout)['status'] != 'passed':
            raise RuntimeError(built.stdout)
        cls.env = dict(os.environ, JAVA_HOME=(ROOT/'build/java-home.txt').read_text().strip(),
                       PACKSANITY_NATIVE_DIR=str(ROOT/'build/native-meson'))
        cls.cli = ROOT/'cli/build/install/cli/bin/cli'
        cls.temp = tempfile.TemporaryDirectory(prefix='packsanity-integration-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.world = Path(cls.temp.name)/'tiny_world.apworld'
        with zipfile.ZipFile(cls.world,'w') as archive:
            for source in (ROOT/'tests/fixtures/tiny_world').rglob('*.py'):
                archive.write(source, 'tiny_world/'+source.name)
        setup = subprocess.run([os.environ.get('PACKSANITY_PYTHON', 'python3'), str(ROOT/'python/tools/prepare_runtime.py')],
                               capture_output=True,text=True,timeout=1800)
        if setup.returncode:
            raise RuntimeError(setup.stderr[-4000:])
        cls.python = Path(setup.stdout.strip())

    def run_pack(self, *options, pack=None):
        return subprocess.run([str(self.cli), str(pack or ROOT/'tests/fixtures/callback-pack'), *options],
                              env=self.env, text=True,capture_output=True,timeout=60)

    def run_native_pack(self, pack, *options):
        native_dir = Path(self.env['PACKSANITY_NATIVE_DIR'])
        return subprocess.run([
            sys.executable, str(ROOT / 'tools/test_pack.py'), str(pack),
            '--host', str(native_dir / 'packsanity-lua'), '--bootstrap', str(native_dir / 'host.lua'),
            *options,
        ], capture_output=True, text=True, timeout=60)

    def run_world(self, *options, world=None):
        return subprocess.run([str(self.python), '-I', '-S',
                               str(ROOT/'tools/test_world.py'), str(world or self.world), *options],
                              env=self.env, text=True,capture_output=True,timeout=60)

    def test_signal_station_pack_replays_both_variants(self):
        result = self.run_pack('--all-variants', '--strict', '--fixture', str(SCENARIOS / 'signal-station-pack.json'),
                               '--json', pack=SIGNAL_PACK)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([variant['variant'] for variant in json.loads(result.stdout)['variants']],
                         ['standard', 'compact'])

    def test_signal_station_world_reconstructs_and_replays_state(self):
        result = self.run_world(
            '--slot', '4', '--slot-name', 'StationTester',
            '--yaml', str(SCENARIOS / 'signal-station-player.yaml'),
            '--slot-data', str(SCENARIOS / 'signal-station-slot-data.json'),
            '--fixture', str(SCENARIOS / 'signal-station-world.json'), '--json',
            world=SIGNAL_WORLD,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_relay_tower_decodes_seed_options_without_yaml(self):
        result = self.run_world('--fixture', str(SCENARIOS / 'relay-tower-world.json'), '--json',
                                world=RELAY_TOWER_WORLD)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_signal_station_companion_modes_resolve_the_expected_json_source(self):
        companion = Path(self.temp.name) / 'signal-station.zip'
        with zipfile.ZipFile(companion, 'w') as archive:
            for file in sorted(SIGNAL_PACK.rglob('*')):
                if file.is_file():
                    archive.write(file, file.relative_to(SIGNAL_PACK).as_posix())
        seed_data = json.loads((SCENARIOS / 'signal-station-slot-data.json').read_text())
        for source, crate_x in (('external', 18), ('hybrid', 20)):
            with self.subTest(source=source):
                fixture = Path(self.temp.name) / f'signal-station-{source}.json'
                fixture.write_text(json.dumps({
                    'slot_data': dict(seed_data, map_source=source),
                    'updates': [{
                        'state': {'stored_data': {
                            'SignalStation:0:4:map': 'Workshop',
                            'SignalStation:0:4:position': {
                                'map': 'Workshop', 'x': 42, 'y': 31, 'beacon': {'x': 60, 'y': 46},
                            },
                        }},
                        'expect': {'map': {'player_markers': [
                            {'map_id': 'Workshop', 'icon_path': 'external-pack/images/player.png',
                             'x': 42, 'y': 31, 'size': 10},
                            {'map_id': 'Workshop', 'icon_path': 'external-pack/images/beacon.png',
                             'x': 60, 'y': 46, 'size': 10},
                        ]}},
                    }],
                }))
                result = self.run_world(
                    '--slot', '4', '--slot-name', 'StationTester',
                    '--yaml', str(SCENARIOS / 'signal-station-player.yaml'),
                    '--external-pack', str(companion), '--fixture', str(fixture), '--json',
                    world=SIGNAL_WORLD,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                yard, workshop = json.loads(result.stdout)['state']['map']['maps']
                self.assertEqual(yard['image_path'], 'external-pack/images/yard.png')
                self.assertEqual(workshop['image_path'], 'external-pack/images/workshop.png')
                self.assertEqual(yard['locations'], [{'location_id': 920101, 'x': crate_x, 'y': 24, 'size': 8}])

    def test_computed_registration_native_callbacks_and_hint_mapping(self):
        result = self.run_pack('--all-variants','--fixture',str(ROOT/'tests/scenarios/example-pack.json'),'--json')
        self.assertEqual(result.returncode,0,result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(len(report['variants']),2)
        for variant in report['variants']:
            self.assertEqual(variant['items'],1)
            self.assertEqual(variant['highlights']['area/chest'],1)
        self.assertEqual('', result.stderr)
        verbose = self.run_pack('--verbose', '--json')
        self.assertEqual(0, verbose.returncode, verbose.stderr)
        self.assertEqual('passed', json.loads(verbose.stdout)['status'])
        self.assertIn('PackSanity callback fixture', verbose.stderr)

    def test_quiet_pack_report(self):
        result = self.run_pack('--all-variants')
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual('', result.stderr)
        self.assertNotIn('PackSanity callback fixture', result.stdout)
        self.assertEqual(['Pack report', 'Errors (0)', '  None', 'Warnings (0)', '  None'],
                         result.stdout.splitlines()[-5:])

    def test_pack_wrapper_groups_repeated_native_and_section_warnings(self):
        pack = Path(self.temp.name) / 'grouped'
        shutil.copytree(ROOT / 'tests/fixtures/callback-pack', pack)
        (pack / 'scripts/init.lua').write_text("""
            print('optional record skipped')
            Tracker:AddLayouts('layout.json')
            Tracker:AddLayouts('layout.json')
            Tracker:AddLocations('locations/main.json')
        """)
        (pack / 'layout.json').write_text('{"panel":{"type":"container"}}')
        (pack / 'locations/main.json').write_text(json.dumps([
            {'name': 'Area', 'sections': [{'name': name, 'ref': 'Missing/' + name}
                                          for name in ('Chest', 'Door')]},
            {'name': 'Area', 'sections': [{'name': 'Second'}]}
        ]))
        result = subprocess.run([str(ROOT / 'test-pack.sh'), str(pack), '--all-variants', '--strict'],
                                text=True, capture_output=True, timeout=300)
        self.assertEqual(1, result.returncode, result.stderr)
        self.assertNotIn('optional record skipped', result.stdout + result.stderr)
        self.assertNotIn('BUILD SUCCESSFUL', result.stdout + result.stderr)
        self.assertNotIn('replacing existing layout', result.stdout + result.stderr)
        errors, remainder = result.stderr.split('Warnings (2)')
        self.assertIn('Errors (0)', errors)
        self.assertIn('Strict validation failed', errors)
        warnings, notes = remainder.split('Compatibility notes (1)')
        self.assertIn('[standard, alternate] Unresolved: Missing/{Chest, Door}', warnings)
        self.assertEqual(1, notes.count('renaming duplicate location "Area"'))

        # With the broken references removed, the same layout and duplicate are allowed.
        (pack / 'locations/main.json').write_text(json.dumps([
            {'name': 'Area', 'sections': [{'name': name}]} for name in ('First', 'Second')
        ]))
        clean = subprocess.run([str(ROOT / 'test-pack.sh'), str(pack), '--strict', '--json'],
                               text=True, capture_output=True, timeout=300)
        self.assertEqual(0, clean.returncode, clean.stderr)
        report = json.loads(clean.stdout)
        self.assertEqual('passed', report['status'])
        self.assertNotIn('warnings', report)
        self.assertNotIn('errors', report)
        self.assertEqual(1, len(report['compatibilityNotes']))
        self.assertNotIn('replacing existing layout', clean.stdout + clean.stderr)

    def test_report_collects_warnings_and_errors_across_variants(self):
        pack = Path(self.temp.name) / 'mixed-results'
        shutil.copytree(ROOT / 'tests/fixtures/callback-pack', pack)
        (pack / 'scripts/init.lua').write_text('''
            print('skipping an optional record')
            if Tracker.ActiveVariantUID == 'standard' then error('init failed') end
            Tracker:AddLocations('locations/main.json')
            Tracker:AddMaps('maps.json')
        ''')
        (pack / 'locations/main.json').write_text(json.dumps([
            {'name': 'Area', 'sections': [{'name': 'Alias', 'ref': 'Missing/Chest'}]}
        ]))
        (pack / 'maps.json').write_text('[{"name":"Area","img":"missing.png"}]')
        result = self.run_pack('--all-variants', pack=pack)
        self.assertEqual(1, result.returncode)
        self.assertIn('FAIL  standard', result.stdout)
        self.assertIn('PASS  alternate', result.stdout)
        self.assertNotIn('skipping an optional record', result.stderr + result.stdout)
        errors, warnings = result.stderr.split('Warnings (2)')
        self.assertIn('Errors (1)', errors)
        self.assertEqual(1, warnings.count('Missing/Chest'))
        self.assertIn('[alternate] Map image missing for Area: missing.png', warnings)
        self.assertIn('[standard]', errors)
        self.assertIn('init failed', errors)
        strict = self.run_pack('--all-variants', '--strict', '--json', pack=pack)
        self.assertEqual(1, strict.returncode)
        report = json.loads(strict.stdout)
        self.assertEqual('failed', report['status'])
        self.assertEqual(1, len(report['errors']))
        self.assertTrue(report['strictFailure'])
        self.assertEqual(2, len(report['warnings']))
        self.assertEqual(['alternate'], [v['variant'] for v in report['variants']])
        self.assertIn('Warnings (2)', strict.stderr)
        self.assertIn('Errors (1)', strict.stderr)

    def test_computed_registrations_activate_objects_immediately(self):
        pack = Path(self.temp.name) / 'computed'
        (pack / 'data').mkdir(parents=True)
        (pack / 'scripts').mkdir()
        (pack / 'manifest.json').write_text('{"package_uid":"computed"}')
        (pack / 'data/objects.txt').write_text(
            '\ufeff[/* item */ {"type":"static",,"codes":"switch,]",},]'
        )
        (pack / 'data/places.json').write_text('[{"name":"Area","sections":[{"name":"Chest"}]}]')
        (pack / 'data/late.json').write_text('[{"type":"toggle","codes":"late"}]')
        (pack / 'scripts/init.lua').write_text("""
            local root = 'data/'
            assert(Tracker:FindObjectForCode('switch') == nil)
            Tracker:AddItems(root .. 'objects.txt')
            assert(Tracker:ProviderCountForCode('switch') == 1)
            Tracker:AddLocations({root .. 'places.json'})
            assert(Tracker:FindObjectForCode('@Area/Chest'))
            Archipelago:AddItemHandler('late', function()
                Tracker:AddItems(root .. 'late.json')
                assert(Tracker:FindObjectForCode('late')).Active = true
            end)
        """)
        scenario = pack.parent / 'computed-scenario.json'
        scenario.write_text(json.dumps({
            'events': [{'type': 'item', 'index': 0, 'item': 1, 'name': 'Late', 'player': 1}],
            'expect': {'items': 2, 'providerCounts': {'late': 1}},
        }))
        result = self.run_pack('--strict', '--fixture', str(scenario), pack=pack)
        self.assertEqual(result.returncode, 0, result.stderr)
        native_dir = Path(self.env['PACKSANITY_NATIVE_DIR'])
        result = subprocess.run([
            sys.executable, str(ROOT / 'tools/test_pack.py'), str(pack),
            '--host', str(native_dir / 'packsanity-lua'), '--bootstrap', str(native_dir / 'host.lua'),
        ], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_lua_jni_round_trips_standard_utf8_and_embedded_nuls(self):
        source = Path(self.temp.name) / 'LuaUnicodeProbe.java'
        source.write_text(r'''
            import dev.nattle.packsanity.lua.LuaNativeRuntime;

            class LuaUnicodeProbe {
                public static void main(String[] args) {
                    try (var lua = new LuaNativeRuntime(16 * 1024 * 1024, 100_000)) {
                        lua.execute(
                            "function echo(s) assert(s:sub(1,4) == '🧭'); " +
                            "assert(utf8.len(s) == 2); return s end " +
                            "function fail(s) error(s) end", "@test"
                        );
                        String text = "🧭" + (char) 0;
                        if (!text.equals(lua.callString("echo", text))) {
                            throw new AssertionError("Lua changed the Unicode text");
                        }
                        try {
                            lua.callString("fail", "🧭");
                            throw new AssertionError("Lua error was lost");
                        } catch (IllegalStateException error) {
                            if (!error.getMessage().endsWith("🧭")) throw error;
                        }
                    }
                }
            }
        ''', encoding='utf-8')
        java = Path(self.env['JAVA_HOME']) / 'bin/java'
        jars = ROOT / 'cli/build/install/cli/lib'
        result = subprocess.run(
            [str(java), '--class-path', str(jars / '*'), str(source)],
            env=self.env, text=True, capture_output=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_live_registration_keeps_duplicate_items_and_stable_late_locations(self):
        pack = Path(self.temp.name) / 'live-definitions'
        for folder in ('items', 'locations', 'scripts'):
            (pack / folder).mkdir(parents=True)
        (pack / 'manifest.json').write_text('{"package_uid":"live-definitions"}')
        (pack / 'items/Étage.json').write_text('[{"type":"static","codes":"shared"}]', encoding='utf-8')
        (pack / 'items/other.json').write_text('[{"type":"toggle","codes":"shared"}]')
        (pack / 'locations/a-late.json').write_text('[{"name":"Area 1","sections":[{"name":"Chest"}]}]')
        (pack / 'locations/b-child.json').write_text(
            '[{"name":"Child","parent":"Area-1","sections":[{"name":"Chest"}]}]'
        )
        (pack / 'locations/z-start.json').write_text('[{"name":"Area-1","sections":[{"name":"Chest"}]}]')
        (pack / 'scripts/init.lua').write_text("""
            local items = 'items/'
            Tracker:AddItems(items .. 'étage.json')
            assert(Tracker:FindObjectForCode('shared').Type == 'static')
            Tracker:AddItems(items .. 'other.json')
            Tracker:AddLocations('locations/z-start.json')
            Tracker:FindObjectForCode('@Area-1/Chest').Highlight = 1
            Archipelago:AddItemHandler('late', function()
                Tracker:AddLocations('locations/b-child.json')
                assert(not Tracker:FindObjectForCode('@Area-1/Child/Chest'))
                Tracker:FindObjectForCode('@Child/Chest').Highlight = 3
                Tracker:AddLocations('locations/a-late.json')
                Tracker:FindObjectForCode('@Area 1/Chest').Highlight = 2
            end)
        """, encoding='utf-8')
        scenario = pack.parent / 'live-definitions-scenario.json'
        scenario.write_text(json.dumps({
            'events': [{'type': 'item', 'index': 0, 'item': 1, 'name': 'Late', 'player': 1}],
            'expect': {'items': 2, 'sections': 3, 'highlights': {
                'area-1/chest': 1, 'area-1--2/chest': 2, 'child/chest': 3,
            }},
        }))
        zipped = pack.with_suffix('.zip')
        with zipfile.ZipFile(zipped, 'w') as archive:
            for path in pack.rglob('*'):
                if path.is_file():
                    archive.write(path, path.relative_to(pack).as_posix())
        for source in (pack, zipped):
            with self.subTest(source=source):
                result = self.run_pack('--strict', '--fixture', str(scenario), pack=source)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_location_parents_only_use_earlier_successful_registrations(self):
        pack = Path(self.temp.name) / 'location-parents.zip'
        with zipfile.ZipFile(pack, 'w') as archive:
            archive.writestr('manifest.json', '{"package_uid":"location-parents"}')
            archive.writestr('locations/unused.json', '[{"name":"Unused"}]')
            archive.writestr('models/rooms.data', '[{"name":"Room","metadata":{"flag":true}}]')
            archive.writestr('locations/child.json',
                             '[{"name":"Child","parent":"Unused","sections":[{"name":"Chest"}]}]')
            archive.writestr('locations/late-child.json',
                             '[{"name":"Annex","parent":"Room","sections":[{"name":"Check"}]},'
                             '{"name":"Hall","parent":"Room","sections":[{"name":"Left"},{"name":"Right"}]}]')
            archive.writestr('locations/ref.json',
                             '[{"name":"Mirror","sections":[{"name":"Alias","ref":"Hall/Right"}]},'
                             '{"name":"Shorthand","sections":[{"name":"Alias","ref":"Annex"}]},'
                             '{"name":"Leaf","sections":[{"name":"Alias","ref":"Annex"}]}]')
            archive.writestr('layouts/fallback.json', '{}')
            archive.writestr('scripts/init.lua', """
                assert(not Tracker:AddLayouts({'layouts/missing.json', 'layouts/fallback.json'}))
                assert(Tracker:AddLocations('models/rooms.data'))
                assert(Tracker:FindObjectForCode('@Room'))
                assert(Tracker:AddLocations('locations/child.json'))
                local chest = assert(Tracker:FindObjectForCode('@Child/Chest'))
                assert(chest.FullID == 'Child/Chest')
                assert(not Tracker:FindObjectForCode('@Unused/Child/Chest'))
                chest.Highlight = 1
                Archipelago:AddItemHandler('late', function()
                    assert(Tracker:AddLocations({'locations/late-child.json', 'locations/ref.json'}))
                    assert(not Tracker:FindObjectForCode('@Room/Annex/Check'))
                    local check = assert(Tracker:FindObjectForCode('@Annex/Check'))
                    assert(check.FullID == 'Annex/Check')
                    assert(Tracker:FindObjectForCode('@Hall/Right'))
                    assert(Tracker:FindObjectForCode('@Mirror/Right') == nil)
                    assert(Tracker:FindObjectForCode('@Mirror/Alias').FullID == 'Mirror/Alias')
                    assert(Tracker:FindObjectForCode('@Shorthand/Check') == nil)
                    local leaf = assert(Tracker:FindObjectForCode('@Leaf/Alias'))
                    assert(leaf.FullID == 'Leaf/Alias')
                    check.Highlight = 2
                end)
            """)
        scenario = pack.with_suffix('.json')
        scenario.write_text(json.dumps({
            'events': [{'type': 'item', 'index': 0, 'item': 1, 'name': 'Late', 'player': 1}],
            'expect': {'highlights': {'child/chest': 1, 'annex/check': 2}},
        }))
        result = self.run_pack('--fixture', str(scenario), '--json', pack=pack)
        self.assertEqual(0, result.returncode, result.stderr)
        variant = json.loads(result.stdout)['variants'][0]
        self.assertCountEqual(["Could not resolve location parent 'Unused' for 'Child'",
                               "Could not resolve referenced location section: Annex"], variant['diagnostics'])
        self.assertIn('layouts/fallback.json', variant['registeredFiles'])
        self.assertNotIn('layouts/missing.json', variant['registeredFiles'])

    def test_active_variant_controls_archipelago_commands_in_both_checkers(self):
        pack = Path(self.temp.name) / 'archipelago-capabilities.zip'
        with zipfile.ZipFile(pack, 'w') as archive:
            archive.writestr('manifest.json', json.dumps({
                'package_uid': 'archipelago-capabilities',
                'variants': {
                    'standard': {'flags': ['ap']},
                    'hint': {'flags': ['ap', 'aphintgame']},
                    'manual': {'flags': ['apmanual']},
                },
            }))
            for variant in ('standard', 'hint', 'manual'):
                archive.writestr(f'{variant}/expected.txt', variant)
            archive.writestr('scripts/init.lua', """
                local variant = assert(io.open('expected.txt')):read('*all')
                assert(Tracker.ActiveVariantUID == variant)
                local manual = variant == 'manual'
                local scout = manual or variant == 'hint'
                assert(Archipelago:StatusUpdate(Archipelago.ClientStatus.READY) == manual)
                assert(Archipelago:LocationChecks({1}) == manual)
                assert(Archipelago:LocationScouts({2}, true) == scout)
            """)
        result = self.run_pack('--all-variants', '--strict', pack=pack)
        self.assertEqual(0, result.returncode, result.stderr)
        for variant in ('standard', 'hint', 'manual'):
            with self.subTest(variant=variant):
                result = self.run_native_pack(pack, '--variant', variant)
                self.assertEqual(0, result.returncode, result.stderr)

    def test_failed_optional_layout_does_not_fail_strict_mode(self):
        pack = Path(self.temp.name) / 'layout-fallback.zip'
        with zipfile.ZipFile(pack, 'w') as archive:
            archive.writestr('manifest.json', '{"package_uid":"layout-fallback"}')
            archive.writestr('layouts/fallback.json', '{}')
            archive.writestr('layouts/broken.json', '{"bad":')
            archive.writestr('layouts/wrong-shape.json', '[]')
            archive.writestr('scripts/init.lua', """
                assert(not Tracker:AddLayouts('layouts/broken.json'))
                assert(not Tracker:AddLayouts('layouts/wrong-shape.json'))
                if not Tracker:AddLayouts('layouts/optional.json') then
                    assert(Tracker:AddLayouts('layouts/fallback.json'))
                end
            """)
        result = self.run_pack('--strict', pack=pack)
        self.assertEqual(0, result.returncode, result.stderr)

    def test_location_reference_prefers_a_registered_suffix_until_exact_file_loads(self):
        pack = Path(self.temp.name) / 'registered-references.zip'
        with zipfile.ZipFile(pack, 'w') as archive:
            archive.writestr('manifest.json', '{"package_uid":"registered-references"}')
            archive.writestr(
                'locations/active.json',
                '[{"name":"Outer","children":[{"name":"Room","sections":[{"name":"Chest"}]}]}]',
            )
            archive.writestr(
                'locations/preferred.json',
                '[{"name":"Annex","children":[{"name":"Room","sections":[{"name":"Chest"}]}]}]',
            )
            archive.writestr('locations/exact.json', '[{"name":"Room","sections":[{"name":"Chest"}]}]')
            archive.writestr(
                'locations/view.json', '[{"name":"Mirror","sections":[{"name":"Alias","ref":"Room/Chest"}]}]'
            )
            archive.writestr('scripts/init.lua', """
                Tracker:AddLocations({'locations/view.json', 'locations/preferred.json', 'locations/active.json'})
                assert(Tracker:FindObjectForCode('@Mirror/Chest') == nil)
                local alias = assert(Tracker:FindObjectForCode('@Room/Chest'))
                assert(alias.FullID == Tracker:FindObjectForCode('@Annex/Room/Chest').FullID)
                assert(alias.FullID == 'Annex/Room/Chest')
                alias.Highlight = 1
                Archipelago:AddItemHandler('load exact location', function()
                    Tracker:AddLocations('locations/exact.json')
                    local exact = assert(Tracker:FindObjectForCode('@Room/Chest'))
                    assert(Tracker:FindObjectForCode('@Mirror/Alias').FullID == 'Mirror/Alias')
                    assert(exact.FullID == 'Room/Chest')
                    exact.Highlight = 2
                end)
            """)
        first = self.run_pack('--strict', '--json', pack=pack)
        self.assertEqual(first.returncode, 0, first.stderr)
        highlights = json.loads(first.stdout)['variants'][0]['highlights']
        self.assertEqual(1, highlights['annex/room/chest'])
        self.assertEqual(0, highlights['outer/room/chest'])
        self.assertNotIn('room/chest', highlights)
        scenario = pack.with_suffix('.json')
        scenario.write_text(json.dumps({
            'events': [{'type': 'item', 'index': 0, 'item': 1, 'name': 'Late', 'player': 1}],
            'expect': {'highlights': {'annex/room/chest': 1, 'room/chest': 2}},
        }))
        result = self.run_pack('--strict', '--fixture', str(scenario), pack=pack)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_sectionless_parents_stop_lookup_before_a_different_parent_supplies_the_check(self):
        pack = Path(self.temp.name) / 'sectionless-parents.zip'
        with zipfile.ZipFile(pack, 'w') as archive:
            archive.writestr('manifest.json', '{"package_uid":"sectionless-parents"}')
            archive.writestr('locations/atlas.json', json.dumps([
                {'name': 'Depot'},
                {'name': 'North', 'children': [
                    {'name': 'Depot', 'sections': [{'name': 'Locker', 'item_count': 2}]},
                    {'name': 'Relay'},
                ]},
                {'name': 'South', 'children': [
                    {'name': 'Relay', 'sections': [{'name': 'Locker', 'item_count': 3}]},
                    {'name': 'Terminal', 'sections': [{'item_count': 4}]},
                ]},
            ]))
            archive.writestr('scripts/init.lua', """
                assert(Tracker:AddLocations('locations/atlas.json'))
                assert(Tracker:FindObjectForCode('@Depot'))
                assert(Tracker:FindObjectForCode('@Depot/Locker') == nil)
                assert(Tracker:FindObjectForCode('@Relay/Locker') == nil)
                assert(Tracker:FindObjectForCode('@North/Depot/Locker').AvailableChestCount == 2)
                assert(Tracker:FindObjectForCode('@South/Relay/Locker').AvailableChestCount == 3)
                local terminal = assert(Tracker:FindObjectForCode('@South/Terminal/'))
                Tracker:FindObjectForCode('@Terminal/').AvailableChestCount = 1
                assert(terminal.AvailableChestCount == 1)
            """)
        result = self.run_pack('--strict', pack=pack)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_native_pack(pack)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_pack_module_search_order_and_load_script_contract(self):
        pack = Path(self.temp.name) / 'module-search.zip'
        with zipfile.ZipFile(pack, 'w') as archive:
            archive.writestr('manifest.json', '{"package_uid":"module-search","variants":{"standard":{}}}')
            archive.writestr('scripts/group/module/init.lua', 'return {...}')
            archive.writestr('group/module.lua', 'error("root module shadows scripts init")')
            archive.writestr('fallback/module/init.lua', 'return 42')
            archive.writestr('scripts/prefer.lua', 'return "scripts file"')
            archive.writestr('scripts/prefer/init.lua', 'error("init shadows file")')
            archive.writestr('scripts/dotted.name.lua', 'error("literal filename shadows nested module")')
            archive.writestr('scripts/dotted/name.lua', 'return 123')
            archive.writestr('scripts/literal.only.lua', 'return 0')
            archive.writestr('scripts/unused.lua', 'invalid Lua !')
            archive.writestr('scripts/Étage.LuA', 'return 456')
            archive.writestr('scripts/Ünit.lua', 'return "base Unicode spelling"')
            archive.writestr('standard/scripts/ünit.lua', 'return "variant Unicode spelling"')
            archive.writestr('scripts/flavor.lua', 'error("base module shadows variant")')
            archive.writestr('standard/scripts/Flavor.LUA', 'return "variant"')
            archive.writestr('scripts/effect.lua', 'calls = (calls or 0) + 1; return false')
            archive.writestr('scripts/init.lua', """
                local module = require('group.module')
                assert(module[1] == 'group.module')
                assert(require('group.module') == module)
                assert(require('group.module.init')[1] == 'group.module.init')
                assert(require('scripts/group/module/init')[1] == 'scripts/group/module/init')
                assert(require('fallback.module') == 42)
                assert(require('prefer') == 'scripts file')
                assert(require('dotted.name') == 123)
                assert(not pcall(require, 'literal.only'))
                assert(require('Étage') == 456)
                assert(require('ÉTAGE') == 456)
                assert(not pcall(require, 'étage'))
                assert(require('Ünit') == 'base Unicode spelling')
                assert(require('ünit') == 'variant Unicode spelling')
                assert(require('flavor') == 'variant')
                assert(require('effect') == false)
                assert(require('effect') == false)
                assert(calls == 1)
                assert(ScriptHost:LoadScript('/scripts/effect.lua') == true)
                assert(ScriptHost:LoadScript('/effect.lua') == false)
                assert(ScriptHost:LoadScript('/scripts/effect.lua') == true)
                assert(calls == 3)
                assert(Tracker:AddClasses('missing.json') == false)
            """)
        result = self.run_pack('--strict', pack=pack)
        self.assertEqual(0, result.returncode, result.stderr)
        native = self.run_native_pack(pack)
        self.assertEqual(0, native.returncode, native.stderr)

    def test_item_registration_skips_non_objects_and_defaults_invalid_fields(self):
        pack = Path(self.temp.name) / 'mixed-items.zip'
        with zipfile.ZipFile(pack, 'w') as archive:
            archive.writestr('manifest.json', '{"package_uid":"mixed-items"}')
            archive.writestr('items/mixed.json', json.dumps([
                42,
                {'type': 'static', 'codes': 'first'},
                {'type': 'static', 'codes': 'second', 'img': {}, 'loop': {}, 'stages': False},
            ]))
            archive.writestr('items/object.json', '{}')
            archive.writestr('items/broken.json', '[{"type":"static"}')
            archive.writestr('scripts/init.lua', """
                assert(not Tracker:AddItems('items/missing.json'))
                assert(not Tracker:AddItems('items/object.json'))
                assert(not Tracker:AddItems('items/broken.json'))
                assert(Tracker:AddItems('items/mixed.json'))
                assert(Tracker:ProviderCountForCode('first') == 1)
                assert(Tracker:ProviderCountForCode('second') == 1)
            """)
        result = self.run_pack('--json', pack=pack)
        self.assertEqual(0, result.returncode, result.stderr)
        variant = json.loads(result.stdout)['variants'][0]
        self.assertEqual(2, variant['items'])
        self.assertEqual(['items/mixed.json'], variant['registeredFiles'])
        self.assertEqual(['Skipped non-object item at index 0 in items/mixed.json'], variant['diagnostics'])
        strict = self.run_pack('--strict', pack=pack)
        self.assertNotEqual(0, strict.returncode)
        self.assertIn('Skipped non-object item', strict.stderr)
        native = self.run_native_pack(pack)
        self.assertEqual(0, native.returncode, native.stderr)

    def test_registration_matches_exact_archive_and_explicit_variant_paths(self):
        pack = Path(self.temp.name) / 'archive-registration-paths.zip'
        with zipfile.ZipFile(pack, 'w') as archive:
            archive.writestr('manifest.json', '{"package_uid":"paths","variants":{"standard":{}}}')
            archive.writestr('items/States.json', '[]')
            archive.writestr('items/states.json', '[{"type":"static","codes":"wrong"}]')
            archive.writestr('items/items.json', '[{"type":"static","codes":"base"}]')
            archive.writestr('standard/items/items.json',
                             '[{"type":"toggle","codes":"variant","initial_active_state":true}]')
            archive.writestr('scripts/init.lua', """
                Tracker:AddItems('items/States.json')
                assert(Tracker:ProviderCountForCode('wrong') == 0)
                Tracker:AddItems('standard/items/items.json')
                assert(Tracker:ProviderCountForCode('variant') == 1)
                local first = assert(Tracker:FindObjectForCode('variant'))
                first.Active = false
                Tracker:AddItems('items/items.json')
                assert(Tracker:ProviderCountForCode('variant') == 1)
                assert(Tracker:FindObjectForCode('variant').Active == false)
                first.Active = true
                assert(Tracker:ProviderCountForCode('variant') == 2)
                assert(Tracker:ProviderCountForCode('base') == 0)
                Archipelago:AddItemHandler('repeat registration', function()
                    Tracker:AddItems('ITEMS/ITEMS.JSON')
                    assert(Tracker:ProviderCountForCode('variant') == 3)
                end)
            """)
        result = self.run_pack('--strict', '--json', pack=pack)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(2, json.loads(result.stdout)['variants'][0]['items'])
        scenario = pack.with_suffix('.json')
        scenario.write_text(json.dumps({
            'events': [{'type': 'item', 'index': 0, 'item': 1, 'name': 'Late', 'player': 1}],
            'expect': {'items': 3, 'providerCounts': {'variant': 3, 'wrong': 0, 'base': 0}},
        }))
        result = self.run_pack('--strict', '--fixture', str(scenario), pack=pack)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_schema_only_locations_and_generated_item_ids(self):
        pack = Path(self.temp.name) / 'schema-and-ids.zip'
        with zipfile.ZipFile(pack, 'w') as archive:
            archive.writestr('manifest.json', '{"package_uid":"schema-and-ids"}')
            archive.writestr('data/areas.json', '[{"name":"Room","custom_metadata":{"group":"example"}}]')
            archive.writestr('items/a.json', '[{"type":"static","img":"one.png"}]')
            archive.writestr('items/b.json', '[{"type":"static","img":"two.png"}]')
            archive.writestr('data/display.json', '[{"img":"three.png"}]')
            archive.writestr('scripts/init.lua', """
                Tracker:AddLocations('data/areas.json')
                assert(Tracker:FindObjectForCode('@Room'))
                Tracker:AddItems({'items/a.json', 'items/b.json'})
                Tracker:AddItems('data/display.json')
                for index = 0, 2 do
                    -- Generated model IDs are available to the client only.
                    assert(Tracker:FindObjectForCode('item-' .. index) == nil)
                    assert(PackSanityItemStates('item-' .. index) ~= '')
                end
            """)
        result = self.run_pack('--strict', '--json', pack=pack)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(3, json.loads(result.stdout)['variants'][0]['items'])

    def test_recoverable_callback_errors_are_diagnostics_and_replay_continues(self):
        pack = Path(self.temp.name) / 'callback-diagnostics'
        shutil.copytree(ROOT / 'tests/fixtures/callback-pack', pack)
        with (pack / 'scripts/init.lua').open('a') as script:
            script.write("""
                local meter = ScriptHost:CreateLuaItem()
                meter.PropertyChangedFunc = function(item, key, value)
                    if key == 'count' and item:Get('maximum') == nil then
                        error('maximum not initialized')
                    end
                end
                meter.ItemState = {}
                meter:Set('count', 1)
                meter:Set('maximum', 5)
                Archipelago:AddItemHandler('observer', function() error('item observer failed') end)
                ScriptHost:AddOnFrameHandler('frame', function() error('frame failed') end)
            """)
        options = ['--fixture', str(SCENARIOS / 'example-pack.json')]
        normal = self.run_pack(*options, '--json', pack=pack)
        self.assertEqual(normal.returncode, 0, normal.stderr)
        variant = json.loads(normal.stdout)['variants'][0]
        self.assertEqual(variant['providerCounts']['sword'], 1)
        self.assertEqual(variant['highlights']['area/chest'], 1)
        messages = variant['diagnostics']
        for error in ('maximum not initialized', 'item observer failed', 'frame failed'):
            self.assertEqual(sum(error in message for message in messages), 1, messages)

        strict = self.run_pack(*options, '--strict', pack=pack)
        self.assertNotEqual(strict.returncode, 0)
        self.assertIn('Warnings (', strict.stderr)
        self.assertEqual(1, strict.stderr.count('item observer failed'))
        self.assertIn('item observer failed', strict.stderr)

    def test_uncaught_init_error_still_fails_normal_check(self):
        pack = Path(self.temp.name) / 'fatal-init'
        shutil.copytree(ROOT / 'tests/fixtures/callback-pack', pack)
        (pack / 'scripts/init.lua').write_text("error('startup failed')")
        result = self.run_pack('--json', pack=pack)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('startup failed', result.stderr)

    def test_wrong_hint_target_expectation_fails(self):
        fixture = Path(self.temp.name)/'bad-hint.json'
        fixture.write_text(json.dumps({'expect':{'highlights':{'Area/Wrong chest':1}}}))
        result = self.run_pack('--fixture',str(fixture))
        self.assertNotEqual(result.returncode,0)
        self.assertIn('mismatch',result.stderr)

    def test_unknown_variant_fails(self):
        self.assertNotEqual(self.run_pack('--variant','nonexistent').returncode,0)

    def test_undeclared_variant_does_not_silently_fall_back(self):
        pack = Path(self.temp.name)/'no-variants'
        shutil.copytree(ROOT/'tests/fixtures/callback-pack',pack)
        manifest = json.loads((pack/'manifest.json').read_text())
        manifest.pop('variants')
        (pack/'manifest.json').write_text(json.dumps(manifest))
        result = self.run_pack('--all-variants','--json',pack=pack)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(len(json.loads(result.stdout)['variants']),1)
        result = self.run_pack('--variant','typo',pack=pack)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('Unknown variant',result.stderr)

    def test_directory_and_zip_loading_match(self):
        archive = Path(self.temp.name)/'callback.zip'
        with zipfile.ZipFile(archive,'w') as zip:
            for source in (ROOT/'tests/fixtures/callback-pack').rglob('*'):
                if source.is_file(): zip.write(source,'wrapper/'+source.relative_to(ROOT/'tests/fixtures/callback-pack').as_posix())
            zip.writestr('wrapper/schema/manifest.json', '{}')
            zip.writestr('README.txt', 'Release notes')
        direct = json.loads(self.run_pack('--json').stdout)['variants']
        zipped = self.run_pack('--json',pack=archive)
        self.assertEqual(zipped.returncode,0,zipped.stderr)
        self.assertEqual(json.loads(zipped.stdout)['variants'],direct)

    def test_real_apworld_import_reconstruction_and_received_item_replay(self):
        result = self.run_world('--fixture',str(ROOT/'tests/scenarios/example-world.json'),'--json')
        self.assertEqual(result.returncode,0,result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['locations'],1)
        self.assertEqual(report['state']['inventory'][0]['count'],1)
        self.assertTrue(report['state']['locations'][0]['reachable'])

    def test_world_can_exclude_a_scripted_location(self):
        fixture = json.loads((ROOT/'tests/scenarios/example-world.json').read_text())
        fixture['slot_data'] = {'exclude_scripted_location': True}
        path = Path(self.temp.name) / 'scripted-exclusion.json'
        path.write_text(json.dumps(fixture))
        result = self.run_world('--fixture', str(path), '--json')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_world_declared_deferred_entrance_updates_reachability_without_pairings(self):
        fixture = Path(self.temp.name) / 'deferred-entrance.json'
        chest = {'id': 2001, 'name': 'Chest', 'region': 'Hall', 'checked': False, 'excluded': False}
        snapshot = {
            'received_items': [{'item_id': 1001, 'location_id': -1, 'player': 4, 'flags': 1}],
            'missing_locations': [2001],
        }
        fixture.write_text(json.dumps({
            'slot_data': {'deferred_discovery': True},
            'updates': [
                {'state': snapshot, 'expect': {
                    'locations': [dict(chest, reachable=False)],
                    'required_stored_data_keys': ['Door:4:0'],
                    'entrances': [],
                }},
                {'state': dict(snapshot, stored_data={'Door:4:0': [105]}), 'expect': {
                    'locations': [dict(chest, reachable=True)],
                    'entrances': [],
                }},
            ],
        }))
        result = self.run_world('--slot', '4', '--fixture', str(fixture), '--json')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_seed_pairings_do_not_force_the_world_to_defer_connections(self):
        fixture = Path(self.temp.name) / 'immediate-entrance.json'
        fixture.write_text(json.dumps({
            'slot_data': {'entrance_pairings': {'Menu': 'Hall'}, 'decoupled': True},
            'updates': [{
                'state': {
                    'received_items': [{'item_id': 1001, 'location_id': -1, 'player': 1, 'flags': 1}],
                    'missing_locations': [2001],
                },
                'expect': {
                    'locations': [{
                        'id': 2001, 'name': 'Chest', 'region': 'Hall', 'checked': False,
                        'reachable': True, 'excluded': False,
                    }],
                    'required_stored_data_keys': [],
                    'entrances': [{
                        'id': 'Menu', 'source_region': 'Menu', 'destination_region': 'Hall',
                        'discovered': None, 'reachable': True, 'direction': 'one_way',
                    }],
                },
            }],
        }))
        result = self.run_world('--fixture', str(fixture), '--json')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_tracker_replay_attaches_local_item_origin_only(self):
        location = {'id': 2001, 'name': 'Chest', 'region': 'Hall', 'checked': False, 'excluded': False}
        fixture = Path(self.temp.name) / 'item-origin.json'
        fixture.write_text(json.dumps({
            'slot_data': {'require_local_item_origin': True},
            'updates': [
                {
                    'state': {'received_items': [{
                        'item_id': 1001, 'location_id': 2001, 'player': player, 'flags': 1,
                    }]},
                    'expect': {'locations': [dict(location, reachable=reachable)]},
                }
                for player, reachable in ((5, False), (4, True))
            ],
        }))
        result = self.run_world('--slot', '4', '--fixture', str(fixture), '--json')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_apworld_wrong_counts_fail(self):
        fixture = Path(self.temp.name)/'bad-world.json'
        fixture.write_text('{"expect":{"locations":999}}')
        result = self.run_world('--fixture',str(fixture))
        self.assertNotEqual(result.returncode,0)
        self.assertIn('mismatch',result.stderr)

    def test_apworld_invalid_container_fails_before_import(self):
        bad = Path(self.temp.name)/'broken.apworld'
        source = Path(self.temp.name)/'broken'
        source.mkdir()
        (source/'__init__.py').write_text('raise RuntimeError("IMPORT SHOULD NOT HAPPEN")')
        (source/'archipelago.json').write_text(json.dumps({'game':'Broken','version':999,'compatible_version':999}))
        with zipfile.ZipFile(bad,'w') as archive:
            for entry in source.iterdir():
                archive.write(entry, f'broken/{entry.name}')
        for world in (bad, source):
            with self.subTest(world=world):
                result = self.run_world(world=world)
                self.assertNotEqual(result.returncode,0)
                self.assertIn('UNSUPPORTED_APWORLD_CONTAINER',result.stderr)
                self.assertNotIn('IMPORT SHOULD NOT HAPPEN',result.stderr)

    def test_python_and_kotlin_prefer_the_package_world_manifest(self):
        world = Path(self.temp.name) / 'tiny_world_with_manifest.apworld'
        source = (ROOT / 'tests/fixtures/tiny_world/__init__.py').read_text()
        with zipfile.ZipFile(world, 'w') as archive:
            archive.writestr('archipelago.json', '{"game":"Ignored","compatible_version":999}')
            archive.writestr(f'{world.stem}/__init__.py', source)
            archive.writestr(f'{world.stem}/archipelago.json', json.dumps({
                'game': 'PackSanity World', 'world_version': '1.2.3',
                'compatible_version': 7, 'minimum_ap_version': '0.6.8',
            }))
        fixture = ROOT / 'tests/scenarios/example-world.json'
        result = self.run_world('--fixture', str(fixture), '--json', world=world)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report['state']['locations'][0]['reachable'])

    def test_directory_symlinks_are_rejected(self):
        pack = Path(self.temp.name)/'symlink-pack'
        shutil.copytree(ROOT/'tests/fixtures/callback-pack', pack)
        (pack/'outside.lua').symlink_to(ROOT/'lua/poptracker_host/registry.lua')
        result = self.run_pack(pack=pack)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('symbolic link', result.stderr)

    def test_pack_scenario_without_player_identity_does_not_activate_hint(self):
        fixture = json.loads((ROOT/'tests/scenarios/example-pack.json').read_text())
        fixture['events'] = [e for e in fixture['events'] if e['type'] != 'connected']
        path = Path(self.temp.name)/'no-identity.json'
        path.write_text(json.dumps(fixture))
        result = self.run_pack('--fixture', str(path))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('mismatch', result.stderr)

    def test_missing_yaml_fails_reconstruction(self):
        world = Path(self.temp.name)/'yaml_world.apworld'
        source = (ROOT/'tests/fixtures/tiny_world/__init__.py').read_text()
        source = source.replace('ut_can_gen_without_yaml = True', 'ut_can_gen_without_yaml = False')
        with zipfile.ZipFile(world, 'w') as archive:
            archive.writestr('yaml_world/__init__.py', source)
        result = self.run_world(world=world)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('YAML', result.stderr)

    def test_missing_dependency_fails_before_world_executes(self):
        world = Path(self.temp.name)/'dependency_world.apworld'
        with zipfile.ZipFile(world, 'w') as archive:
            archive.writestr('dependency_world/__init__.py', 'raise RuntimeError("MUST NOT IMPORT")')
            archive.writestr('dependency_world/requirements.txt', 'unbundled_dependency>=1')
        result = self.run_world(world=world)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('not bundled', result.stderr)
        self.assertNotIn('MUST NOT IMPORT', result.stderr)

    def test_world_prints_go_to_stderr_without_corrupting_json(self):
        world = Path(self.temp.name)/'printing_world.apworld'
        source = (ROOT/'tests/fixtures/tiny_world/__init__.py').read_text()
        with zipfile.ZipFile(world, 'w') as archive:
            archive.writestr('printing_world/__init__.py', 'print("WORLD IMPORT LOG")\n'+source)
        result = self.run_world('--json', world=world)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['status'], 'passed')
        self.assertIn('WORLD IMPORT LOG', result.stderr)

    def test_apworld_imports_staged_registration_and_json_fallback(self):
        world = Path(self.temp.name)/'registration_world.apworld'
        source = (ROOT/'tests/fixtures/tiny_world/__init__.py').read_text()
        with zipfile.ZipFile(world, 'w') as archive:
            archive.writestr('registration_world/requirements.txt', 'schema==0.7.8.0\n')
            archive.writestr('registration_world/__init__.py',
                             'from worlds.AutoSNIClient import SNIClient, Read, SnesReader, SnesData\n'
                             'from orjson import orjson\n'
                             'assert orjson.loads(orjson.dumps({"sample": 1})) == {"sample": 1}\n'+source)
        result = self.run_world('--fixture', str(ROOT/'tests/scenarios/example-world.json'), '--json', world=world)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['state']['inventory'][0]['count'], 1)

    def test_world_generation_error_without_a_message_reports_its_type(self):
        world = Path(self.temp.name)/'error_world.apworld'
        source = (ROOT/'tests/fixtures/tiny_world/__init__.py').read_text()
        source = source.replace('    def create_regions(self):',
                                '    def generate_early(self):\n        raise AttributeError\n\n'
                                '    def create_regions(self):')
        with zipfile.ZipFile(world, 'w') as archive:
            archive.writestr('error_world/__init__.py', source)
        result = self.run_world('--json', world=world)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stderr.splitlines()[-1], 'FAIL AttributeError')

    def make_mapped_world(self, external=False, wrapped=False, uppercase=False):
        name = 'mapped_world'
        archive_root = name.title() if uppercase else name
        world = Path(self.temp.name)/(archive_root+'.apworld')
        source = (ROOT/'tests/fixtures/tiny_world/__init__.py').read_text()
        config = {'map_page_folder':'tracker', 'map_page_maps':['maps.json'],
                  'map_page_locations':['locations.json']}
        if external:
            config['external_pack_key'] = 'companion'
        source = source.replace('    ut_can_gen_without_yaml = True',
                                '    ut_can_gen_without_yaml = True\n    tracker_world = '+repr(config))
        maps = json.dumps({'maps':[{'name':'Hall', 'img':'hall.png'}]})
        locations = json.dumps([{'name':'Hall', 'sections':[{'name':'Chest'}],
                                'map_locations':[{'map':'Hall','x':1,'y':2}]}])
        def chunk(kind, data):
            return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data))
        png = (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>2I5B',1,1,8,6,0,0,0))+
               chunk(b'IDAT',zlib.compress(b'\x00\xff\x00\x00\xff'))+chunk(b'IEND',b''))
        prefix = 'wrapper/' if wrapped else ''
        with zipfile.ZipFile(world,'w') as archive:
            archive.writestr(prefix+archive_root+'/__init__.py',source)
            if not external:
                archive.writestr(prefix+archive_root+'/tracker/maps.json',maps)
                archive.writestr(prefix+archive_root+'/tracker/locations.json',locations)
                archive.writestr(prefix+archive_root+'/tracker/hall.png',png)
        companion = Path(self.temp.name)/'companion.zip'
        if external:
            with zipfile.ZipFile(companion,'w') as archive:
                archive.writestr('maps.json',maps)
                archive.writestr('locations.json',locations)
                archive.writestr('hall.png',png)
        return world, companion

    def test_companion_map_paths_are_validated_in_the_companion(self):
        world, companion = self.make_mapped_world(external=True)
        result = self.run_world('--external-pack',str(companion),'--json',world=world)
        self.assertEqual(result.returncode,0,result.stderr)
        map = json.loads(result.stdout)['state']['map']['maps'][0]
        self.assertEqual(map['image_path'],'external-pack/hall.png')
        self.assertEqual(map['locations'][0]['location_id'],2001)

    def test_missing_companion_image_fails(self):
        world, companion = self.make_mapped_world(external=True)
        with zipfile.ZipFile(companion) as archive:
            contents = {name:archive.read(name) for name in archive.namelist() if name != 'hall.png'}
        with zipfile.ZipFile(companion,'w') as archive:
            for name, data in contents.items(): archive.writestr(name,data)
        result = self.run_world('--external-pack',str(companion),world=world)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('Map image not found in companion',result.stderr)

    def test_unusable_explicit_companion_fails_verification(self):
        world, companion = self.make_mapped_world(external=True)
        with zipfile.ZipFile(companion, 'w') as archive:
            archive.writestr('README.txt', 'No maps in this archive')
        result = self.run_world('--external-pack', str(companion), world=world)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('could not use companion map pack', result.stderr)

    def test_wrapped_apworld_is_rejected_by_the_package_gate(self):
        world, _ = self.make_mapped_world(wrapped=True)
        result = self.run_world('--json',world=world)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('INVALID_APWORLD',result.stderr)

    def test_uppercase_apworld_maps_use_the_normalized_archive(self):
        world, _ = self.make_mapped_world(uppercase=True)
        result = self.run_world('--json',world=world)
        self.assertEqual(result.returncode,0,result.stderr)
        map = json.loads(result.stdout)['state']['map']['maps'][0]
        self.assertEqual(map['image_path'],'mapped_world/tracker/hall.png')
        self.assertEqual(map['locations'][0]['location_id'],2001)

    def test_apworld_directory_reconstructs_maps_and_replays_state(self):
        world, _ = self.make_mapped_world(uppercase=True)
        parent = Path(self.temp.name) / 'world source'
        with zipfile.ZipFile(world) as archive:
            archive.extractall(parent)
        source = parent / world.stem
        fixture = ROOT / 'tests/scenarios/example-world.json'
        result = self.run_world('--fixture', str(fixture), '--json', world=source)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['world'], str(source.resolve()))
        self.assertEqual(report['updates'], 1)
        world_map = report['state']['map']['maps'][0]
        self.assertEqual(world_map['image_path'], 'mapped_world/tracker/hall.png')
        self.assertEqual(world_map['locations'][0]['location_id'], 2001)

    def test_required_yaml_reconstructs_when_provided(self):
        world = Path(self.temp.name)/'yaml_world.apworld'
        source = (ROOT/'tests/fixtures/tiny_world/__init__.py').read_text()
        source = source.replace('ut_can_gen_without_yaml = True','ut_can_gen_without_yaml = False')
        with zipfile.ZipFile(world,'w') as archive:
            archive.writestr('yaml_world/__init__.py',source)
        yaml = Path(self.temp.name)/'player.yaml'
        player_options = ('name: PackSanity\ngame: PackSanity World\nPackSanity World:\n'
                          '  exclude_locations: [Early checks]\n')
        yaml.write_text(player_options)
        result = self.run_world('--yaml',str(yaml),'--json',world=world)
        self.assertEqual(result.returncode,0,result.stderr)
        locations = json.loads(result.stdout)['state']['locations']
        self.assertEqual(len(locations), 1)
        self.assertTrue(locations[0]['excluded'])

        yaml.write_text(player_options.replace('Early checks', 'Unknown check'))
        result = self.run_world('--yaml', str(yaml), world=world)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Unknown excluded locations: Unknown check', result.stderr)

        yaml.write_text(player_options + '  exclude_locations: []\n')
        result = self.run_world('--yaml', str(yaml), world=world)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Duplicate key exclude_locations', result.stderr)

        yaml.write_text(
            'name: PackSanity\ngame: PackSanity World\n'
            'defaults: &defaults {exclude_locations: [Early checks]}\n'
            'PackSanity World:\n  <<: *defaults\n'
        )
        result = self.run_world('--yaml', str(yaml), '--json', world=world)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)['state']['locations'][0]['excluded'])

    def test_interpreter_enforces_single_loaded_world(self):
        code = '''
import sys
sys.path.insert(0, sys.argv[1])
from packsanity_ut_adapter import MobileUniversalTracker
tracker=MobileUniversalTracker()
tracker.load_world(sys.argv[2], 'tiny_world')
tracker.load_world(sys.argv[2], 'tiny_world')
try:
    tracker.load_world(sys.argv[3], 'other_world')
except Exception as error:
    assert 'new interpreter' in str(error).lower(), str(error)
else:
    raise RuntimeError('world switch must fail')
'''
        other = Path(self.temp.name)/'other_world.apworld'
        with zipfile.ZipFile(other,'w') as archive: archive.writestr('other_world/__init__.py','')
        result = subprocess.run([str(self.python),'-I','-S','-c',code,
                                 str(ROOT/'build/python/payload'),str(self.world),str(other)],capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr)


if __name__ == '__main__':
    unittest.main()
