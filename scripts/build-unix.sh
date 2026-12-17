#!/usr/bin/env bash
# Build JavaHL (API jar + JNI + libsvn) from a verified Subversion source tree on Linux or macOS.
# Usage: build-unix.sh SRC_DIR STAGE_DIR      (needs JAVA_HOME; dependencies installed by the workflow)
# Result: STAGE_DIR/svn-javahl.jar and STAGE_DIR/native/{libsvnjavahl-1.*,libsvn_*-1.*}
set -euo pipefail
src=$(cd "${1:?src}" && pwd); stage=${2:?stage}; mkdir -p "$stage"; stage=$(cd "$stage" && pwd)
: "${JAVA_HOME:?JAVA_HOME must point to a JDK 21}"
os=$(uname -s)
prefix=$stage/_install
# Subversion >= 1.15 refuses to configure JavaHL without a JUnit jar (only used for its tests,
# never shipped). Fetch it from Maven Central and pin its SHA-1.
junit=$stage/junit-4.13.2.jar
curl -fsSL -o "$junit" https://repo1.maven.org/maven2/junit/junit/4.13.2/junit-4.13.2.jar
echo "8ac9e16d933b6fb43bc7f576336b8f4d7eb5ba12  $junit" > "$stage/junit.sha1"
if command -v sha1sum >/dev/null; then sha1sum -c "$stage/junit.sha1"; else shasum -a 1 -c "$stage/junit.sha1"; fi
args=(--prefix="$prefix" --enable-javahl --with-jdk="$JAVA_HOME" --with-junit="$junit"
      --disable-nls --disable-mod-activation --without-apxs
      # Drop features at configure time instead of deleting libraries afterwards.
      --without-berkeley-db --without-gnome-keyring --without-kwallet --without-swig --without-ctypesgen)
if [[ $os == Darwin ]]; then
    b=$(brew --prefix)
    # Homebrew's "serf" is HashiCorp Serf, not the Apache HTTP library; build Apache serf from source.
    serf_ver=1.3.10
    serf_prefix=$stage/_serf
    serf_base=https://dist.apache.org/repos/dist/release/serf
    mkdir -p "$stage/serf-src"; (
        cd "$stage/serf-src"
        curl -fsSLO "$serf_base/serf-$serf_ver.tar.bz2"; curl -fsSLO "$serf_base/serf-$serf_ver.tar.bz2.sha512"
        [[ $(awk '{print $1; exit}' "serf-$serf_ver.tar.bz2.sha512") == $(shasum -a 512 "serf-$serf_ver.tar.bz2" | awk '{print $1}') ]] \
            || { echo "SHA-512 mismatch for serf" >&2; exit 1; }
        tar xjf "serf-$serf_ver.tar.bz2"; cd "serf-$serf_ver"
        # serf 1.3.10 pokes into ASN1_STRING, which is opaque since OpenSSL 1.1/3: use the accessors.
        sed -i '' -e 's/nm->d\.ia5->data/((const char *)ASN1_STRING_get0_data(nm->d.ia5))/g' \
                  -e 's/nm->d\.ia5->length/ASN1_STRING_length(nm->d.ia5)/g' buckets/ssl_buckets.c
        scons -j"$(getconf _NPROCESSORS_ONLN)" PREFIX="$serf_prefix" APR="$(brew --prefix apr)" \
              APU="$(brew --prefix apr-util)" OPENSSL="$(brew --prefix openssl@3)" ZLIB="$(xcrun --show-sdk-path)/usr"
        scons install
    )
    args+=(--with-apr="$(brew --prefix apr)" --with-apr-util="$(brew --prefix apr-util)"
           --with-serf="$serf_prefix" --with-sqlite="$(brew --prefix sqlite)"
           --with-lz4=internal --with-utf8proc=internal)
    export PKG_CONFIG_PATH="$serf_prefix/lib/pkgconfig:$b/lib/pkgconfig:$(brew --prefix sqlite)/lib/pkgconfig:${PKG_CONFIG_PATH:-}"
else
    args+=(--with-serf=/usr --with-lz4=internal --with-utf8proc=internal)
fi
cd "$src"
./configure "${args[@]}"
jobs=$(getconf _NPROCESSORS_ONLN)
make -j"$jobs"
# The JavaHL Java rules race under -j (flaky "cannot access NodeKind"); build them serially.
make javahl
make install
make install-javahl

mkdir -p "$stage/native"
jar=$(find "$prefix" "$src/subversion/bindings/javahl" -name 'svn-javahl.jar' -print -quit)
[[ -n "$jar" ]] || { echo "svn-javahl.jar not found" >&2; exit 1; }
cp "$jar" "$stage/svn-javahl.jar"
ext=so; [[ $os == Darwin ]] && ext=dylib
jni=$(find "$prefix/lib" -maxdepth 1 \( -name "libsvnjavahl-1.$ext" -o -name 'libsvnjavahl-1.jnilib' \) -print -quit)
[[ -n "$jni" ]] || { echo "JNI library not found" >&2; exit 1; }
# Use the name expected by the Subclipse fragment, including when the build emits .jnilib.
cp -L "$jni" "$stage/native/libsvnjavahl-1.$ext"
# Dereference the version symlinks so each ZIP entry is a regular file.
for l in "$prefix"/lib/libsvn_*-1.*; do
    case "$os:$l" in
        Linux:*.so.0) cp -L "$l" "$stage/native/$(basename "$l")" ;;
        Darwin:*-1.0.dylib) cp -L "$l" "$stage/native/$(basename "$l")" ;;
    esac
done
ls -l "$stage/native"
