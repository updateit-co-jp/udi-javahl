# udi-javahl

Apache Subversion **JavaHL** (API JAR + JNI + libsvn) builds per OS, for bundling into
[udi-subclipse](https://github.com/updateit-co-jp/udi-subclipse).

## How the three repositories fit together

1. **This repo** – run the *Build JavaHL* workflow (`workflow_dispatch`). It downloads
   `subversion-X.Y.Z.tar.gz`, verifies the published SHA-512, builds on every OS, smoke-tests each
   build (version check, JNI load source, local checkout/commit/update), and only if **all** selected
   platforms pass publishes a GitHub Release tagged **`vX.Y.Z`** (the Subversion version).
2. **Release assets** (one ZIP per OS/CPU + `SHA256SUMS`):
   `javahl-X.Y.Z-{linux-x86_64,linux-aarch64,macos-aarch64,macos-x86_64,windows-x86_64}.zip`
   Layout: `lib/svn-javahl.jar`, `native/*`, `LICENSE`, `NOTICE`, `PROVENANCE.md`, `SHA256SUMS`.
3. **udi-subclipse** pins `tag` + per-asset SHA-256 in `releng/javahl/javahl-release.properties`.
   Its release build downloads and verifies those assets and bundles them (it never uses `latest`).

## Releasing a new Subversion version

Actions → *Build JavaHL* → Run workflow. Leave `svn_version` empty for the latest version on
dist.apache.org, or give e.g. `1.15.0`. An existing release/tag is never overwritten.
Afterwards bump `tag` and the `sha256.*` pins in udi-subclipse
(`bash releng/javahl/fetch-javahl.sh --print-hashes` prints them).

## Build notes

| Platform | Runner | Notes |
| --- | --- | --- |
| linux-x86_64 | ubuntu-22.04 | Old glibc (2.35) on purpose. Needs libapr/libaprutil/libserf/OpenSSL/SQLite from the OS. `RPATH=$ORIGIN`. |
| linux-aarch64 | ubuntu-22.04-arm | Same as linux-x86_64, on the native arm64 runner (free for public repos). |
| macos-aarch64 / x86_64 | macos-14 / macos-15-intel | Homebrew deps (apr, serf, …) are copied next to the JNI and relinked to `@loader_path`; ad-hoc signed, **not notarized**. Minimum macOS is the runner's. |
| windows-x86_64 | windows-2022 | libsvn via Subversion's CMake + vcpkg; Subversion 1.15's CMake build has no JavaHL target, so the JNI DLL is built by `windows/jni`. The VC++ runtime is **not** bundled. |

Berkeley DB, GNOME Keyring, KWallet, SWIG and NLS are disabled at configure time.
No upstream source is patched.

Apache License 2.0 (see `LICENSE`); the built binaries additionally carry Subversion's own
LICENSE/NOTICE.

Windows on ARM (windows-aarch64) is intentionally not built; x86_64 DLLs are the supported Windows target.
