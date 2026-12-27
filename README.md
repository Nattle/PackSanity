# PackSanity

PackSanity is a standalone library for loading PopTracker packs and reconstructing Universal Tracker APWorlds. Embed the runtime in a Kotlin, C, or C++ application, or use the command-line tools to verify an archive. Applications supply networking, storage, and UI.

PackSanity is licensed under [GPL version 3 only](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md).

## Use a release

Download matching archives from [GitHub Releases](https://github.com/Nattle/PackSanity/releases).
Use the Maven archive for Kotlin and Android, the iOS archive for Apple mobile targets,
and the matching Lua host archive for JVM development on macOS arm64 or Linux x86-64.
Check the Linux archive against `manifest-linux.json` and the other three against
`manifest.json`. See [platform setup](docs/releasing.md#use-the-artifacts).

Starting with 0.2.1 the Kotlin loader includes Android and iOS implementations of
`LuaPackRuntime` and `UniversalTrackerJsonRuntime`. The [mobile setup guide](docs/releasing.md#kotlin-runtimes-from-021)
covers native linking, asset installation and session ownership.

## PopTracker engine

The native library builds the [pinned PopTracker 0.36.0 core](native/upstream/README.md) from source. PopTracker handles JSON registration, Lua objects, item changes, provider counts and accessibility. PackSanity selects archive layers, reports compatibility issues, and projects state into the existing client models. The CLI and embedded runtimes use the same engine.

For packs without item callbacks, `LuaPackSession.setProviderCounts` supplies inventory to Lua queries and native region rules. When pack callbacks take over, the session discards those counts and returns to the pack’s own items.

Use matching loader and native library versions. The bundled Lua bootstrap requires the native tracker bindings. The [compatibility matrix](docs/compatibility-matrix.md#poptracker) covers section paths, read modes, and features that require an application.

The first native build downloads PopTracker, luaglue and Lua 5.4.9 using [SHA-256 pins](native/upstream/sources.lock.json). The PopTracker archive also supplies the JSON header. Run `python3 tools/prepare_native.py` to prefetch them for offline native builds. The verified archives and patched sources stay under the ignored `build/` directory. [Review the headless adaptations](native/upstream/README.md#local-adaptations).

## Build from source

Install Git, Make, a full JDK 21, C and C++17 compilers, Python 3, Meson 1.3+, and Ninja. Set `JAVA_HOME` to the full JDK containing `include/jni.h` and make `meson`, `ninja`, and `python3` available on your `PATH`.

### Local libraries and CLI

Run these commands from the repository root.

```sh
./gradlew :loader:assemble :cli:installDist
make build
```

Gradle builds the Kotlin JVM loader and CLI. Make runs Meson to build the Lua host and PopTracker core in `build/meson`.

- **Lua JNI.** To include JNI, run `make build MESON_ARGS=-Djni=true`. Point `PACKSANITY_NATIVE_DIR` at `build/meson` when running a JVM consumer.
- **CPython bridge.** Use Python 3 with pip, then run `make python-native` to build the optional bridge in `build/python-native-meson`. This prepares the pinned CPython, Archipelago, and Universal Tracker runtime. Set `PACKSANITY_PYTHON` to select the bootstrap interpreter for this build or the APWorld checker. [Runtime pins](python/runtime.lock.json)

### Pack checker

Once the required tools are installed, the bundled smoke test can be your first command.

```sh
./test-pack.sh tests/fixtures/minimal --strict
```

`test-pack.sh` builds the CLI with Gradle and the Lua JNI library with Meson in `build/native-meson` before checking the pack.

## Verify an archive

### PopTracker pack

> `./test-pack.sh /path/to/pack.zip --all-variants --strict`

Use a ZIP or an unpacked directory. Pass `--variant UID` in place of `--all-variants` to check one variant.

The checker runs every selected variant and reports **Errors** first, then **Warnings**, followed by **Compatibility notes** when needed. Strict mode can fail a check on warnings without labeling them as runtime errors. Compatibility notes never fail a check.

Use `--verbose` to see build logs, Lua `print` output and raw PopTracker messages such as layout replacements. Build failures always show their logs.

- Reads `manifest.json`, runs Lua initialization, and parses the items, maps, locations, and layouts registered by the selected variant. [Module lookup and item registration rules](docs/compatibility-matrix.md#poptracker)
- Runs frame handlers, records recoverable callback errors in each variant’s diagnostics, and checks that active highlights point to registered locations or sections.
- With `--strict`, fails on callback errors, parser diagnostics, unresolved section references, or missing map images. Successful Archipelago mapping loads are logged at info level.
- With `--fixture`, replays events such as item receipts and hints. A scenario can assert item provider counts, Archipelago location mappings, and hint highlights.

### Pack ZIP

Run the same pack command against the ZIP you plan to ship. The loader checks the archive as it opens it.

- Enforces limits on archive size, entry count, individual file size, and total expanded size.
- Locates the manifest and registered files at the archive root or under a wrapper folder.
- Ignores entries with unsafe paths, such as absolute paths or paths with a `..` segment.

### APWorld

```sh
./test-world.sh /path/to/world.apworld --slot-data /path/to/slot-data.json
./test-world.sh /path/to/dev-folder --slot-data /path/to/slot-data.json
```

The [runtime lock](python/runtime.lock.json) pins CPython 3.13.15, Archipelago 0.6.8
and Universal Tracker 0.3.10. PackSanity stages the headless tracker routines.
During reconstruction, APWorlds can import `UT_VERSION` and `UT_VERSION_TUPLE`
from `worlds.tracker`.
The client UI and launcher are excluded.

Pass a `.apworld` archive or the source package directory containing `__init__.py`.
Pass the seed's slot data and add `--yaml /path/to/player.yaml` when the world needs the original player options.
For a companion map archive, add `--external-pack /path/to/maps.zip`.

- Checks the package structure and validates any declared runtime compatibility versions.
- Imports the world and reconstructs its tracker graph from the seed inputs.
- Checks that referenced map images and marker icons exist.
- With `--fixture`, replays server state and can assert inventory, checks, and reachability.

Both commands return nonzero on failure. Use `--json` for machine-readable reports. [Options and scenario formats](docs/testing.md)

## Embed the library

### Kotlin

Add `dev.nattle.packsanity:loader:<version>` to your Gradle dependencies. For a local build, run `./gradlew :loader:publishToMavenLocal` and use `mavenLocal()`. The default source build targets JVM. Enable Android with `-PenableAndroid=true` or iOS arm64 device and simulator targets with `-PenableIos=true`. [Artifact setup for JVM, Android, and iOS](docs/releasing.md#use-the-artifacts)

- **PopTracker packs.** Use `PackSanityPackParser` and `LuaTrackerPackageLoader` with a `PackageArchive` and a `LuaPackRuntimeFactory`. On JVM, use `NativeLuaPackRuntime`. Keep the Lua session open while applying updates and close it when finished.
- **APWorlds.** Use `EmbeddedUniversalTrackerRuntime` with a `UniversalTrackerJsonRuntime` implementation, or call the Python `MobileUniversalTracker` adapter directly. Accumulate server packets into complete snapshots before passing them to the runtime.

### C and C++

Run `make install` to build and install the Lua host. Use `packsanity/lua_host.h` and the `packsanity-lua` pkg-config package. Use `pkg-config --static --libs packsanity-lua` when linking statically to include the C++ runtime. Run `make python-native` to build the optional CPython bridge exposed by `packsanity/python_host.h`. [Native build options](docs/testing.md#native-builds)

Serialize native calls and use a new handle or process when switching APWorlds. [Supported APIs and limits](docs/compatibility-matrix.md)

## Run regression tests

### Test fixtures

- **Minimal pack** checks that a basic PopTracker pack loads and runs its Lua scripts. [`minimal`](tests/fixtures/minimal)
- **Callback pack** checks that item receipts and hints update the tracker across variants. [`callback-pack`](tests/fixtures/callback-pack)
- **Signal Station pack** tests layouts, settings, map access rules, and successful Archipelago mapping loads under strict checking. [`signal-station`](tests/fixtures/signal-station)
- **Signal Station APWorld** tests rebuilding a tracker from seed data and player settings, loading maps, and replaying progress. [`signal_station`](tests/fixtures/signal_station)
- **Relay Tower APWorld** tests rebuilding without a player YAML file and updating which locations are reachable when seed options change. [`relay_tower`](tests/fixtures/relay_tower)
- **Tiny World APWorld** isolates item and check replay and tests when a world chooses to reveal entrances. [`tiny_world`](tests/fixtures/tiny_world)

[Fixture commands and scenarios](docs/testing.md)

The [native replay](docs/testing.md#verify-the-c-bridge-with-real-archives) includes EldenRing
0.2.0 and ERMaps for slot-data, map selection and player-position checks.

### Run the suites

Install Python 3.13 with pip. If `python3` points to another installation, set
`PACKSANITY_PYTHON` to the path returned by `command -v python3.13`.

```sh
./gradlew spotlessApply :loader:jvmTest
make test
python3.13 -m unittest discover -s python/src/test/python
python3.13 tests/test_integration.py
```

The Python tests fetch and stage the locked runtime inputs on first use.

## Publish a release

Use a clean checkout on an Apple silicon Mac with the [release prerequisites](docs/releasing.md#build-and-verify)
and GitHub CLI authenticated for the same repository as `origin`. Set `VERSION` to
the intended version without the leading `v` (for example, `export VERSION=0.2.0`).

```sh
./scripts/release.sh --version "$VERSION" --dry-run
./scripts/release.sh --version "$VERSION"
```

**The second command publishes to GitHub after confirmation.** It builds and
verifies Android, iOS and macOS locally, then pushes the tag. It uses a matching
local Linux bundle when available. Otherwise it requests only the Linux host job
from GitHub Actions. It verifies the uploaded draft before publishing.

| To | Add this flag |
| --- | --- |
| Build and verify locally without creating a tag or uploading | `--build-only` |
| Recheck existing archives in `build/release/dist` and release their original commit | `--reuse` |
| Push the tag and upload assets for review without publishing | `--draft` |
| Build just the host bundle on Linux x86-64 | `--host-only` |

See [release and retry instructions](docs/releasing.md#publish-a-github-release)
for staging Linux output locally or resuming a draft.

[Third-party notices](THIRD_PARTY_NOTICES.md)
