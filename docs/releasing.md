# Build and use release artifacts

## Artifact contents

| Asset | Contents |
| --- | --- |
| `packsanity-<version>-maven.tar.gz` | Maven repository for the Kotlin loader (JVM, Android, iOS device and simulator) and the Android runtime AAR |
| `packsanity-<version>-ios.tar.gz` | C headers, arm64 device and simulator static bridge libraries, CPython framework, standard library, and modules |
| `packsanity-<version>-lua-<platform>.tar.gz` | Host Lua and JNI libraries, C headers, and pkg-config metadata |
| `manifest.json` | Maven, iOS and macOS archive checksums, targets, runtime pins and source identifiers |
| `manifest-linux.json` | Linux host archive checksum, target, runtime pins and source identifiers |

## Use the artifacts

Verify each archive’s SHA-256 checksum against its corresponding manifest and use the same version for
all platforms. Extract the Maven bundle and configure it as a repository for
`dev.nattle.packsanity`. Add `dev.nattle.packsanity:loader:<version>` to the consumer's
`commonMain` dependencies.

- **JVM.** Set `PACKSANITY_NATIVE_DIR` to the matching host bundle's `lib` folder.
- **Android.** Add `dev.nattle.packsanity:runtime-android:<version>` to `androidMain`.
  Use `dev.nattle.packsanity.lua.LuaNativeRuntime` and
  `dev.nattle.packsanity.ut.PythonNativeRuntime`. Resolve Python paths with
  `PythonRuntimeAssets(context).install()`. The AAR includes the runtime for
  `arm64-v8a` with 16 KiB ELF alignment.
- **iOS.** Use `include/packsanity/lua_host.h` and `include/packsanity/python_host.h` for
  C interop. Link both static libraries, libc++ (`-lc++`) and `Python.framework` from the matching
  `iphoneos` or `iphonesimulator` slice. Embed and sign the framework. Copy the slice's
  `lib` and `modules` into an app resource directory. Give the C bridge that directory as
  Python home and its `modules` subdirectory as the module path.

[Consumer examples for Gradle, JVM, iOS, and Android](../tests/consumer/)

## Build and verify

Local builds use the development identifier in `VERSION.txt`. The release script supplies
`--version` to Gradle and the native pkg-config generator and checks the installed
version before archiving. Set `VERSION` to the release tag without its leading `v`
(for example, `export VERSION=0.2.0`).

Build the mobile and macOS release bundles on an Apple silicon Mac with Xcode,
Git, Make, JDK 21, Meson 1.3+, Ninja,
Python 3.13 with pip, and Android SDK 37 with build tools 37.0.0, NDK 27.3.13750724,
and CMake 3.22.1. Use a full JDK with `bin/javac` and `include/jni.h`. If
`JAVA_HOME` is unset or lacks these files, the release script checks macOS for JDK 21,
then Homebrew’s `openjdk@21`, then Gradle’s Java toolchain. It prints the selected
JDK before running tests. To select Homebrew’s JDK explicitly, run
`export JAVA_HOME="$(brew --prefix openjdk@21)/libexec/openjdk.jdk/Contents/Home"`.

For a local build without tagging or uploading, run

```sh
export ANDROID_HOME=/path/to/android/sdk
./scripts/release.sh --version "$VERSION" --build-only
```

The script runs the source tests, builds the mobile and macOS archives in
`build/release/dist`, and verifies their checksums and integration with a temporary
consumer project. The host build starts with a fresh `build/release-inputs/host-meson`
directory to pick up current Meson options. To add device or simulator smoke tests,
run `python3.13 tools/verify_release.py build/release/dist` with `--android-device SERIAL`
or `--ios-simulator UUID`.

## Publish a GitHub release

Use a clean checkout on your Mac with Git push access to `origin` and GitHub CLI
authenticated for the same repository. The account needs permission to create tags
and releases, and to dispatch Actions when a Linux bundle is missing.

```sh
./scripts/release.sh --version "$VERSION" --dry-run
./scripts/release.sh --version "$VERSION"
```

The second command asks for confirmation, builds and verifies locally, then pushes
the version tag. It uses a matching local Linux bundle if available. Otherwise it
dispatches only the Linux host job at the tag, waits for completion and downloads
its output. It checks the version, source commit, source digest and archive checksums
before uploading four archives and two manifests to a draft. It downloads the draft
and compares every file with the local copy before publishing and printing the URL.
Versions with a hyphen are published as prereleases.

- `--tag v0.2.0` is equivalent to `--version 0.2.0`.
- `--reuse` uses the existing `build/release/dist` and reruns consumer verification.
  The tag targets the commit recorded in the manifest, even after pulling newer
  scripts. That commit must be in the current history and match the source digest.
  Run `./scripts/release.sh --version "$VERSION" --reuse --dry-run` to check the
  recorded commit and local archives before retrying without `--dry-run`.
- `--draft` pushes the tag and uploads the verified assets but leaves publication
  for review. Run again with `--reuse` to publish or retry an interrupted upload.
  The script refuses to replace published releases or move a conflicting tag.
- `--yes` skips interactive confirmation. `--dry-run` checks the local plan without
  building, contacting GitHub or writing a tag.

To avoid GitHub builds entirely, run the following on an x86-64 Linux machine or VM
at the same commit with a C/C++ compiler, JDK 21, Meson, Ninja and Python 3.13.

```sh
./scripts/release.sh --version "$VERSION" --host-only
```

Copy the resulting `build/release/dist-host-linux-x86_64` directory, including its
original `manifest.json`, into `build/release/` on the Mac. The script creates
`manifest-linux.json` for the upload. The manual GitHub workflow also
supports `mobile`, `linux-host` and `all` builds. Its jobs only produce artifacts.
