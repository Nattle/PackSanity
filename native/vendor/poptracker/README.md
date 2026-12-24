# PopTracker headless source dependency

The Meson, Android and iOS builds compile the same C++17 sources directly into
PackSanity. This snapshot is self-contained. No desktop executable, SDL, network
client, Git submodule checkout or download is needed at build time.

| Source | Files |
| --- | --- |
| [PopTracker v0.36.0](https://github.com/black-sliver/PopTracker/tree/575ee4b29be8e555b7bfa4895e4206f246b399be) (GPLv3) | Selected files under `src/core`, `src/luasandbox/require.h`, the file reader from `src/luasandbox/luapackio.cpp`, and LICENSE |
| [luaglue](https://github.com/black-sliver/luaglue/tree/3e8bcfc043db33a2efe8b9a03e7dfc20ad3f2cb0) (MIT) | Headers and LICENSE from PopTracker's pinned submodule |
| [JSON for Modern C++ 3.12.0](https://github.com/black-sliver/PopTracker/tree/575ee4b29be8e555b7bfa4895e4206f246b399be/lib/json) (MIT) | `lib/json/include/nlohmann/json.hpp` and its license |

## Local adaptations

PackSanity modified the snapshot on 2026-12-12. The upstream tracker owns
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

## Verifying the snapshot

From the PackSanity root, run the following with an upstream checkout that includes
the pinned commit and its luaglue submodule.

```sh
python3 tools/verify_poptracker.py /path/to/PopTracker --diff
```

Use `--luaglue /path/to/luaglue` for a separate clone. The comparison reads Git
objects at the pin, regardless of the checked-out branch. It expects 33 identical
files, 13 functional adaptations and five headers with only `[[maybe_unused]]`
annotations. The verifier compares the latter byte for byte after removing the annotations. A changed file count or adaptation
list fails the check. Review the diff even when the list is unchanged, since
additional edits inside an adapted file still require review.

## Updating

Start with a clean checkout of the pinned revision and initialize `lib/luaglue`.
Compare the files listed above with their upstream counterparts. Apply the
upstream diff from the pin to the new revision, reviewing the local adaptations
and any changed APIs. Keep the in-memory Pack adapter and port changes to the
file reader from LuaPackIO. Update this pin, the licenses, THIRD_PARTY_NOTICES.md,
the host's PopVersion and the compatibility matrix together. Check the Meson
source list if files change. Run the tests in docs/testing.md, including both
pack checkers, then verify the mobile builds as described in docs/releasing.md.
