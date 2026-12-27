# Native source dependencies

Meson, Android CMake and the iOS release builder run `python3 tools/prepare_native.py`.
The script checks the SHA-256 of each archive against [sources.lock.json](sources.lock.json)
before reading it. A missing or corrupt cache entry triggers a download. A checksum
mismatch on download stops configuration. Keep `build/native-downloads/` for offline reuse.
The script stages only selected files under `build/native-sources/`, reapplies
[headless.patch](headless.patch) with Git and installs the in-memory [Pack adapter](pack.h).
Edits to generated files are overwritten during configuration.

| Source | Files |
| --- | --- |
| [PopTracker v0.36.0](https://github.com/black-sliver/PopTracker/tree/575ee4b29be8e555b7bfa4895e4206f246b399be) (GPLv3) | Selected files under `src/core`, `src/luasandbox/require.h`, the file reader from `src/luasandbox/luapackio.cpp`, and LICENSE |
| [luaglue](https://github.com/black-sliver/luaglue/tree/3e8bcfc043db33a2efe8b9a03e7dfc20ad3f2cb0) (MIT) | Headers and LICENSE from PopTracker's pinned submodule |
| [JSON for Modern C++ 3.12.0](https://github.com/black-sliver/PopTracker/tree/575ee4b29be8e555b7bfa4895e4206f246b399be/lib/json) (MIT) | `lib/json/include/nlohmann/json.hpp` and its license |
| [Lua 5.4.9](https://www.lua.org/ftp/lua-5.4.9.tar.gz) (MIT) | C sources and headers from `src`, README and `doc/readme.html` |

## Local adaptations

PackSanity adapted the PopTracker sources on 2026-12-12. The upstream tracker owns
item state, code lookup, rule evaluation, accessibility and registration. The
adapter in `../../src/poptracker.cpp` manages its lifetime, connects signals,
and exposes registration results and operations through the existing Lua host.

- On 2026-12-24, PackSanity marked optional header helpers `[[maybe_unused]]`
  because each compilation unit uses a different subset.
- `core/pack.h` implements only the in-memory file, module, variant and version
  interface needed here. The caller supplies the file selected by archive lookup.
- `core/tracker.*` removes desktop link handling and application globals, keeps
  PackSanity's instruction hook, bounds rule convergence, and exposes registration
  order to the adapter. It checks for explicit client provider counts before
  using the upstream item cache. The adapter invalidates rule caches on changes
  and drops the override when the pack takes ownership. Diagnostics go to stderr to preserve JSON output.
- The item and location sources include callback error reporting, Lua reference
  and stack fixes, safer numeric handling, and an optional host accessibility
  override. The default comes from the upstream tracker. The headers include
  explicit standard library dependencies. luaglue treats error text as data.
- `luasandbox/require.h` looks up registered text modules, allowing a fallback
  to in-memory preloads. `luasandbox/packfile.h` adapts the file methods to
  Lua-owned strings, handles end-of-file and checked reads, and omits disk access.
- The host supplies the restricted libraries from PopTracker's `src/poptracker.cpp`.
  The headless script adapter follows `src/core/scripthost.cpp` for watch dispatch.
  Applications supply frames, AP packets and UI actions.

## Updating

Verify new archive hashes against the intended releases and match luaglue to
PopTracker’s submodule revision. Update the lock and review the selected files,
including licenses. Rebase the patch on a clean copy of the new selection.
To regenerate it, place the original and adapted PopTracker trees in sibling
directories named `a` and `b`, omit the local `core/pack.h` from both, and run
`git diff --no-index --no-prefix -U2 a b` from their parent. Git exits with 1
when it finds differences. Save the reviewed diff as `headless.patch`.

Run `python3 tools/prepare_native.py` from the repository root. Check the Meson
source list, THIRD_PARTY_NOTICES.md, the host’s PopVersion and the compatibility
matrix. Run the [regression suites](../../docs/testing.md) and verify the
[mobile builds](../../docs/releasing.md).
