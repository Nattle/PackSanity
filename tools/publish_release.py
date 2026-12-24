#!/usr/bin/env python3
"""Build PackSanity locally, stage verified GitHub assets, and publish the release."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

from build_release import BUILD, ROOT, configure_release_jdk, output, run, working_tree_digest

DIST = BUILD / "release/dist"
LINUX = BUILD / "release/dist-host-linux-x86_64"
WORKFLOW = "build-release.yml"


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def source_digest(commit):
    # Reproduce release_manifest's byte-level digest even for a previous local build.
    archive = subprocess.check_output(["git", "archive", "--format=tar", commit], cwd=ROOT)
    digest = hashlib.sha256()
    with tarfile.open(fileobj=io.BytesIO(archive)) as tree:
        for entry in sorted(tree, key=lambda item: os.fsencode(item.name)):
            if entry.isfile():
                digest.update(os.fsencode(entry.name) + b"\0" + hashlib.file_digest(tree.extractfile(entry), "sha256").digest())
    return digest.hexdigest()


def check_bundle(directory, version, commit, digest, linux=False):
    manifest = json.loads((directory / "manifest.json").read_text())
    if (manifest["version"], manifest["sourceBaseCommit"], manifest["sourceTreeSha256"]) != (version, commit, digest):
        raise ValueError(f"Version or source mismatch in {directory}. Rebuild from {commit}.")
    targets = ["lua-linux-x86_64"] if linux else ["maven", "ios", "lua-darwin-aarch64"]
    expected = {f"packsanity-{version}-{target}.tar.gz" for target in targets}
    entries = manifest["artifacts"]
    if len(entries) != len(expected) or {item["file"] for item in entries} != expected:
        raise ValueError(f"Unexpected release archive list in {directory}")
    files = []
    for item in entries:
        path = directory / item["file"]
        if sha256(path) != item["sha256"]:
            raise ValueError(f"Checksum mismatch for {path}")
        files.append(path)
    return files


def linux_build(tag, version, commit):
    def runs():
        return json.loads(output("gh", "run", "list", "--workflow", WORKFLOW, "--commit", commit,
                                 "--event", "workflow_dispatch", "--json", "databaseId,headBranch"))

    previous = {row["databaseId"] for row in runs()}
    print(f"Requesting only the Linux host build for {tag}...", flush=True)
    run("gh", "workflow", "run", WORKFLOW, "--ref", tag, "-f", f"version={version}", "-f", "target=linux-host")
    for _ in range(40):
        time.sleep(3)
        for row in runs():
            if row["databaseId"] not in previous and row["headBranch"] == tag:
                identifier = str(row["databaseId"])
                run("gh", "run", "watch", identifier, "--exit-status", "--interval", "15")
                with tempfile.TemporaryDirectory(dir=LINUX.parent) as temp:
                    run("gh", "run", "download", identifier, "--name", "packsanity-linux-host", "--dir", temp)
                    LINUX.mkdir(exist_ok=True)
                    for path in Path(temp).iterdir():
                        if path.is_file():
                            path.replace(LINUX / path.name)
                return
    raise RuntimeError(f"Could not identify the Linux run for {tag}. Check GitHub Actions before retrying.")


def release_info(tag):
    result = subprocess.run(["gh", "release", "view", tag, "--json", "isDraft,url,assets"],
                            cwd=ROOT, text=True, capture_output=True)
    if result.returncode == 0:
        return json.loads(result.stdout)
    if "release not found" in result.stderr.lower():
        return None
    raise RuntimeError(result.stderr.strip() or f"Unable to check release {tag}")


def stage(tag, version, commit, assets):
    expected = {name: sha256(path) for name, path in assets.items()}
    release = release_info(tag)
    if release is None:
        run("gh", "release", "create", tag, "--verify-tag", "--draft", "--title", f"PackSanity {version}",
            "--target", commit, "--generate-notes")
    elif not release["isDraft"]:
        raise ValueError(f"{tag} is already published")
    elif {item["name"] for item in release["assets"]} - set(assets):
        raise ValueError(f"Unexpected assets in the {tag} draft. Review it before retrying.")
    print(f"Uploading {len(assets)} assets to the {tag} draft...", flush=True)
    run("gh", "release", "upload", tag, *assets.values(), "--clobber")
    with tempfile.TemporaryDirectory() as temp:
        run("gh", "release", "download", tag, "--dir", temp)
        if {path.name: sha256(path) for path in Path(temp).iterdir()} != expected:
            raise ValueError(f"Downloaded assets differ from the local files. Left {tag} as a draft.")


def publish(args):
    version = args.version
    tag = f"v{version}"
    head = output("git", "rev-parse", "HEAD")
    head_digest = source_digest(head)
    if head_digest != working_tree_digest():
        raise ValueError("Release requires a clean source tree. Check git status for local changes.")
    commit = head
    if args.reuse:
        commit = json.loads((DIST / "manifest.json").read_text())["sourceBaseCommit"]
        if not re.fullmatch("[0-9a-f]{40}", commit):
            raise ValueError("Invalid manifest commit")
        run("git", "merge-base", "--is-ancestor", commit, head)
    digest = head_digest if commit == head else source_digest(commit)
    if args.reuse:
        check_bundle(DIST, version, commit, digest)
    print(f"PackSanity {tag} from {commit}", flush=True)
    use_linux = False
    if (LINUX / "manifest.json").exists():
        try:
            check_bundle(LINUX, version, commit, digest, linux=True)
            use_linux = True
        except (OSError, ValueError, KeyError) as error:
            print(f"Ignoring stale Linux output ({error})")
    print("Reuse local macOS and mobile archives." if args.reuse else "Build macOS and mobile archives locally.")
    print("Use local Linux archive." if use_linux else "Build only the Linux host on GitHub Actions.")
    if args.dry_run:
        print("Dry run complete. No builds, tags or uploads.")
        return
    if not shutil.which("gh"):
        raise ValueError("Install GitHub CLI and run gh auth login first.")
    repo = output("gh", "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner")
    origin = output("git", "remote", "get-url", "--push", "origin").removesuffix(".git")
    if not origin.lower().endswith(("/" + repo.lower(), ":" + repo.lower())):
        raise ValueError(f"GitHub CLI selected {repo}, which differs from origin.")
    release = release_info(tag)
    if release and not release["isDraft"]:
        raise ValueError(f"{tag} is already published")
    ref = f"refs/tags/{tag}"
    refs = output("git", "ls-remote", "origin", ref, ref + "^{}")
    if refs and refs.splitlines()[-1].split()[0] != commit:
        raise ValueError(f"Remote tag {tag} points to a different commit")
    action = "stage a draft" if args.draft else "publish"
    if not args.yes and input(f"Tag {commit[:12]} and {action} for {repo} {tag}? [y/N] ").lower() not in ("y", "yes"):
        raise SystemExit("Cancelled")
    if args.reuse:
        print("Rechecking the existing archives with the local consumer...", flush=True)
        configure_release_jdk()
        run(sys.executable, "tools/verify_release.py", DIST)
    else:
        run(sys.executable, "tools/build_release.py", "--verify", "--version", version)
    if output("git", "rev-parse", "HEAD") != head or working_tree_digest() != head_digest:
        raise ValueError("Source changed during verification. Check git status before retrying.")
    files = check_bundle(DIST, version, commit, digest)
    if not refs:
        run("git", "push", "origin", f"{commit}:{ref}")
    if not use_linux:
        linux_build(tag, version, commit)
    files += check_bundle(LINUX, version, commit, digest, linux=True)
    linux_manifest = LINUX / "manifest-linux.json"
    shutil.copyfile(LINUX / "manifest.json", linux_manifest)
    files.extend([DIST / "manifest.json", linux_manifest])
    stage(tag, version, commit, {path.name: path for path in files})
    if not args.draft:
        flags = ["--prerelease"] if "-" in version else []
        run("gh", "release", "edit", tag, "--draft=false", "--verify-tag", *flags)
    print(f"PackSanity {tag} {'draft staged' if args.draft else 'published'} at {release_info(tag)['url']}")


def main():
    parser = argparse.ArgumentParser(prog="scripts/release.sh", description=__doc__)
    version = parser.add_mutually_exclusive_group(required=True)
    version.add_argument("--version", help="Release version, e.g. 0.2.0")
    version.add_argument("--tag", help="Release tag, e.g. v0.2.0")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--build-only", action="store_true", help="Build and verify locally without GitHub")
    mode.add_argument("--host-only", action="store_true", help="Build only this host without GitHub")
    mode.add_argument("--reuse", action="store_true", help="Verify and release existing mobile and macOS archives")
    parser.add_argument("--android-sdk", default=os.getenv("ANDROID_HOME", os.getenv("ANDROID_SDK_ROOT")))
    parser.add_argument("--draft", action="store_true", help="Leave the verified GitHub release as a draft")
    parser.add_argument("--yes", action="store_true", help="Skip interactive confirmation")
    parser.add_argument("--dry-run", action="store_true", help="Show the plan without building or uploading")
    args = parser.parse_args()
    if args.tag is not None:
        args.version = args.tag.removeprefix("v")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9][A-Za-z0-9.-]*)?", args.version):
        parser.error("Use a version such as 0.2.0")
    if args.android_sdk:
        os.environ["ANDROID_HOME"] = str(Path(args.android_sdk).resolve())
    if args.build_only or args.host_only:
        if args.draft:
            parser.error("--draft requires a GitHub release")
        if not args.dry_run:
            run(sys.executable, "tools/build_release.py", "--verify", "--version", args.version,
                *(["--host-only"] if args.host_only else []))
        return
    publish(args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(f"Release failed: {error}")
