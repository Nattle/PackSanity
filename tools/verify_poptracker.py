#!/usr/bin/env python3
"""Compare the compiled snapshot to upstream Git objects without modifying either tree."""

import argparse
import difflib
from pathlib import Path
import subprocess
import sys

VENDOR = Path(__file__).resolve().parents[1] / "native/vendor/poptracker"
REVISION = "575ee4b29be8e555b7bfa4895e4206f246b399be"
# Each entry must have a documented reason in the snapshot README.
ADAPTED = {
    "core/jsonitem.cpp", "core/jsonutil.h", "core/location.cpp",
    "core/locationsection.cpp", "core/locationsection.h", "core/luaitem.cpp",
    "core/luaitem.h", "core/pack.h", "core/tracker.cpp", "core/tracker.h",
    "luaglue/luainterface.h", "luasandbox/require.h", "luasandbox/packfile.h",
}
# These headers must differ only by the optional C++17 helper annotations.
ANNOTATED = {"core/direction.h", "core/layoutclass.h", "core/layouttypes.h", "core/rule.h", "core/util.h"}
SOURCES = {
    "JSON-LICENSE": "lib/json/LICENSE.MIT",
    "LICENSE": "LICENSE",
    "nlohmann/json.hpp": "lib/json/include/nlohmann/json.hpp",
    "luasandbox/packfile.h": "src/luasandbox/luapackio.cpp",
}


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("poptracker", type=Path, help="Local upstream Git repository")
    parser.add_argument("--luaglue", type=Path, help="Defaults to the upstream submodule")
    parser.add_argument("--diff", action="store_true", help="Show all local adaptations")
    args = parser.parse_args()
    glue = args.luaglue or args.poptracker / "lib/luaglue"
    glue_revision = git(args.poptracker, "rev-parse", REVISION + ":lib/luaglue").decode().strip()
    changed = set()
    identical = 0
    for file in sorted(VENDOR.rglob("*")):
        if not file.is_file():
            continue
        name = file.relative_to(VENDOR).as_posix()
        if name == "README.md":
            continue
        if name.startswith("luaglue/"):
            original = git(glue, "show", glue_revision + ":" + file.name)
        else:
            source = SOURCES.get(name, "src/" + name)
            original = git(args.poptracker, "show", REVISION + ":" + source)
        local = file.read_bytes()
        if local == original:
            identical += 1
            continue
        if name in ANNOTATED and local.replace(b"[[maybe_unused]] ", b"") != original:
            sys.exit(f"Unexpected changes beyond helper annotations: {name}")
        changed.add(name)
        print("adapted", name)
        if args.diff:
            sys.stdout.writelines(difflib.unified_diff(
                original.decode().splitlines(True), local.decode().splitlines(True),
                "upstream/" + name, "local/" + name,
            ))
    print(f"{identical} identical, {len(changed)} adapted")
    if identical + len(changed) != 51:
        sys.exit("Review snapshot inventory: expected 51 upstream files including licenses")
    expected = ADAPTED | ANNOTATED
    if changed != expected:
        sys.exit(f"Review changed adaptation list: {sorted(changed ^ expected)}")


if __name__ == "__main__":
    main()
