#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ "$#" -eq 0 ]; then
    echo "usage: $0 PACK_DIRECTORY_OR_ZIP [--variant UID | --all-variants] [--fixture JSON] [--strict] [--json] [--verbose]" >&2
    exit 2
fi
if [ "$1" = "--help" ] || [ "$1" = "-h" ]; then
    cat <<'USAGE'
usage: test-pack.sh PACK_DIRECTORY_OR_ZIP [--variant UID | --all-variants] [--fixture JSON] [--strict] [--json] [--verbose]
Run native Lua registration discovery, parse the registered pack, and exercise callbacks.
--fixture replays connection/item/hint events and asserts the resulting model/runtime state.
--strict fails on callback errors, parser diagnostics, unresolved references or missing map images.
Strict checks preserve warning labels. Compatibility notes never fail a check.
--verbose shows build logs, raw native messages and Lua print output.
See docs/testing.md for scenarios and pass criteria.
USAGE
    exit 0
fi
verbose=false
for arg in "$@"; do
    if [ "$arg" = "--verbose" ]; then verbose=true; fi
done

build_checker() {
    "$root/gradlew" -p "$root" :cli:installDist :cli:writeJavaHome || return $?
    JAVA_HOME=$(cat "$root/build/java-home.txt") || return $?
    export JAVA_HOME
    meson setup --reconfigure "$root/build/native-meson" "$root" -Djni=true || return $?
    meson compile -C "$root/build/native-meson" -j 4
}

export PACKSANITY_NATIVE_DIR="$root/build/native-meson"
cli="$root/cli/build/install/cli/bin/cli"
if "$verbose"; then
    build_checker >&2
    exec "$cli" "$@"
fi

work=$(mktemp -d)
trap 'rm -f "$work/build" "$work/native" "$work/report"; rmdir "$work"' EXIT
build_checker >"$work/build" 2>&1 || {
    code=$?
    cat "$work/build" >&2
    exit "$code"
}

# PopTracker writes directly to the process stderr. Let the checker collect those
# messages separately from its own failure report. Preserve unexpected JVM failures.
code=0
PACKSANITY_CHECK_DIR="$work" "$cli" "$@" 2>"$work/native" || code=$?
if [ -s "$work/report" ]; then
    cat "$work/report" >&2
elif [ "$code" -ne 0 ]; then
    cat "$work/native" >&2
fi
exit "$code"
