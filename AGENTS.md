# PackSanity agent guide

Read README.md, docs/testing.md and docs/compatibility-matrix.md before changing loading behavior.
Keep README.md in sync with changes to supported behavior, developer commands, and test fixtures.
Update the relevant sections in the same change.
This repo owns the portable loading/runtime layer. App UI, network clients, catalogs,
platform preferences and application MVI belong outside it. Do not add sibling-checkout paths,
application UI dependencies or game-specific loader switches.

Never introduce pack-specific fixes or workarounds in this repository. Use upstream PopTracker
behavior as the authority for compatibility. Fix shared runtime behavior with a synthetic
regression test and report pack defects to the user. Synthetic game names belong only to tests.

Preserve the public PopTracker APIs, APWorld gates, standard PopTracker metadata and PackSanity capability keys.

- `loader/src/commonMain`: archive contracts/safety, parser, models, Lua session and APWorld APIs.
- `native`: bounded Lua C implementation, owned Lua sources, JNI and CPython JSON boundary.
- `meson.build`, `meson.options`: native targets, bridge options, tests and pkg-config installation; Kotlin builds stay in Gradle.
- `lua/poptracker_host`: ordered fragments of one lexical Lua chunk; never require separately.
- `python/src/main`: tracker-only APWorld import/reconstruction/projections and runtime templates.
- `python/runtime.lock.json`: source/core/dependency selection. Preserve notices when staging.
- `test-pack.sh`, `test-world.sh`: developer-facing integrations; no silently skipped failures.

This repo is standalone. Do not use external apps or their test helpers as build or test dependencies.
Before adding or maintaining APWorld behavior, check the pinned Universal Tracker and Archipelago
sources for the same logic. Prefer calling upstream APIs or staging the smallest reusable upstream
routine from the verified source. Remove the local duplicate when upstream covers it. Keep PackSanity
code focused on the headless runtime boundary and compatibility differences, and verify those
differences with regression scenarios. Preserve upstream notices when staging routines.
Changes must be original or properly attributed/licensed. Maintain THIRD_PARTY_NOTICES.md and source
licenses. Never distribute another author's real pack fixture without permission.

Validate changes with `./gradlew spotlessApply :loader:jvmTest`, `make test`, and
`python3.13 -m unittest discover -s python/src/test/python`, and
`python3.13 tests/test_integration.py`. Run Gradle builds sequentially. Validate runtime changes
with a relevant real archive when available, plus a scenario that actually tests affected behavior.
Whenever testing a real pack or APWorld reveals a feature that exercises a previously untested
path, add a regression test that exercises the feature and verifies its behavior. Prefer extending
the core test suites or shared scenarios under active development. Use a dedicated feature test
when it provides clearer coverage.
For APWorlds, use seed-shaped slot data/YAML where reconstruction requires it. A package listing
or a successful import alone does not prove reconstruction, maps or state replay.
Keep native calls and world sessions serialized; a world switch needs a new interpreter/process.

## Pull requests

- List the features changed in every PR description.
- Include a Mermaid diagram with high-level boxes when it helps explain what was added.
- Include steps to reproduce the original bug when applicable.
