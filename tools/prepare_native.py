#!/usr/bin/env python3
"""Prepare verified native sources for Meson, Android CMake and iOS."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
INPUTS = ROOT / "native/upstream"


def archive(pin, cache):
    expected = pin["sha256"]
    path = cache / (expected + ".tar.gz")
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == expected:
        return path
    with urllib.request.urlopen(pin["sourceUrl"], timeout=60) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch for {pin['sourceUrl']}")
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        download = Path(tmp) / path.name
        download.write_bytes(data)
        download.replace(path)
    return path


def select(name, source, core):
    if name == "lua":
        if source.parent == Path("src") and source.suffix in (".c", ".h"):
            return Path("lua") / source.name
        if source.as_posix() in ("README", "doc/readme.html"):
            return Path("lua") / source.name
    elif name == "luaglue":
        if source.parent == Path(".") and (source.suffix == ".h" or source.name == "LICENSE"):
            return Path("poptracker/luaglue") / source
    elif name == "poptracker":
        if source.parent == Path("src/core") and source.name in core:
            return Path("poptracker/core") / source.name
        return {
            "LICENSE": "poptracker/LICENSE",
            "lib/json/LICENSE.MIT": "poptracker/JSON-LICENSE",
            "lib/json/include/nlohmann/json.hpp": "poptracker/nlohmann/json.hpp",
            "src/luasandbox/luapackio.cpp": "poptracker/luasandbox/packfile.h",
            "src/luasandbox/require.h": "poptracker/luasandbox/require.h",
        }.get(source.as_posix())


def stage(lock, cache, tree):
    for name, pin in lock.items():
        with tarfile.open(archive(pin, cache), "r:gz") as bundle:
            for member in bundle:
                if not member.isfile():
                    continue
                source = Path(*Path(member.name).parts[1:])
                relative = select(name, source, lock["poptracker"]["coreFiles"])
                if relative:
                    target = tree / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(bundle.extractfile(member).read())
    required = ["lua/readme.html", "poptracker/LICENSE", "poptracker/JSON-LICENSE",
                "poptracker/luaglue/LICENSE", "poptracker/nlohmann/json.hpp"]
    required.extend("poptracker/core/" + name for name in lock["poptracker"]["coreFiles"])
    for name in required:
        if not (tree / name).is_file():
            raise ValueError(f"Missing upstream file: {name}")
    tracker = tree / "poptracker"
    shutil.copyfile(INPUTS / "pack.h", tracker / "core/pack.h")
    # Without a ceiling Git can discover the parent checkout and silently skip
    # every patch path outside the current repository-relative directory.
    subprocess.run(["git", "apply", "--no-index", "--whitespace=nowarn",
                    INPUTS / "headless.patch"], cwd=tracker, check=True,
                   env=dict(os.environ, GIT_CEILING_DIRECTORIES=str(tree)))


def prepare(build):
    lock = json.loads((INPUTS / "sources.lock.json").read_text())
    cache = build / "native-downloads"
    cache.mkdir(parents=True, exist_ok=True)
    output = build / "native-sources"
    with tempfile.TemporaryDirectory(dir=build) as tmp:
        tree = Path(tmp)
        stage(lock, cache, tree)
        # Preserve timestamps for incremental builds. Remove obsolete glob inputs.
        for path in output.rglob("*"):
            if path.is_file() and not (tree / path.relative_to(output)).exists():
                path.unlink()
        for path in tree.rglob("*"):
            if path.is_file():
                target = output / path.relative_to(tree)
                if not target.is_file() or target.read_bytes() != path.read_bytes():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    path.replace(target)


if __name__ == "__main__":
    prepare(ROOT / "build")
