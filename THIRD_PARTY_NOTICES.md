# Third-party notices

## PopTracker 0.36.0

PackSanity includes a modified headless subset of [PopTracker](https://github.com/black-sliver/PopTracker/tree/575ee4b29be8e555b7bfa4895e4206f246b399be)
by black-sliver and contributors under GPL version 3. See LICENSE and
`native/upstream/README.md` for the source revisions and changes.

### luaglue

MIT License

Copyright (c) 2023 black-sliver

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

### JSON for Modern C++ 3.12.0

MIT License

Copyright (c) 2013-2025 Niels Lohmann

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## Original PackSanity sources

MIT License

Copyright (c) 2026 Natalie Waxler

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## Lua 5.4.9 (pinned source)

Copyright © 1994–2026 Lua.org, PUC-Rio.

PackSanity compiles the unmodified Lua 5.4.9 sources from the [official release](https://www.lua.org/ftp/lua-5.4.9.tar.gz).
Their original copyright and license are also present in the source distribution.

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
associated documentation files (the “Software”), to deal in the Software without restriction,
including without limitation the rights to use, copy, modify, merge, publish, distribute,
sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions: the above copyright notice and this
permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED “AS IS”, WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING
BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM,
DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.


## CPython, Archipelago and Python dependencies

`python/runtime.lock.json` pins CPython 3.13.15 (PSF license), Archipelago 0.6.8 (MIT),
PyYAML 6.0.3 (MIT), schema 0.7.8 (MIT), typing-extensions 4.15.0 (PSF-2),
pathspec 1.0.4 (MPL-2), and packaging 26.1 (Apache-2.0 or BSD-2-Clause).
Sources/dependencies are fetched at build time, not copied from a
consumer checkout. `python/tools/stage_runtime.py` retains their original notices in the
staged payload's `notices/` folder. Distribute those notices with any runtime bundle.
Pathspec source is staged unmodified; preserve its source and MPL obligations when distributing.
The trimmed Archipelago payload is upstream source with a selected-world namespace and narrowly
scoped tracker-only import templates, not the upstream desktop tracker application.
The staged `Generate.py` contains Archipelago's option-rolling routines for APWorld imports.

Kotlin, kotlinx.coroutines and kotlinx.serialization dependencies use the Apache 2.0 license.
Their published artifacts are resolved through Gradle; retain relevant dependency notices in
binary distributions. The Gradle wrapper is provided under the Gradle Apache 2.0 license.

The Android AAR also includes libraries built using CPython's pinned Android dependency
inputs for OpenSSL 3.0.21, SQLite 3.50.4, libffi 3.4.4, bzip2 1.0.8 and XZ Utils 5.4.6.
Their notices are in the AAR under `assets/packsanity/notices/`.

## Universal Tracker 0.3.10 (MIT)

The build verifies the pinned Universal Tracker release archive and stages
the headless generation, starting inventory filtering, item validation, item
replay, and event sweep routines from `TrackerCore.py`. It also stages the
map entrance and event matching and reachability rules from `TrackerClient.py`. PackSanity
adapts the client's entrance storage-key handling.
[Universal Tracker 0.3.10 release](https://github.com/FarisTheAncient/Archipelago/releases/tag/Tracker_v0.3.10)

The [upstream license](python/licenses/UniversalTracker-MIT.txt) is included in
the staged runtime as `notices/UniversalTracker-MIT.txt`.
