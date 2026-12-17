#!/usr/bin/env bash
# Download the Subversion source tarball and verify it against the published SHA-512.
# Usage: fetch-source.sh VERSION DEST_DIR   -> prints the extracted source directory
set -euo pipefail
ver=${1:?version}; dest=${2:?dest}
[[ $ver =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "bad version: $ver" >&2; exit 2; }
mkdir -p "$dest"; cd "$dest"
tar="subversion-$ver.tar.gz"
for base in https://dist.apache.org/repos/dist/release/subversion https://archive.apache.org/dist/subversion; do
    if curl -fsSLO "$base/$tar" && curl -fsSLO "$base/$tar.sha512"; then ok=1; break; fi
done
[[ ${ok:-} ]] || { echo "could not download $tar" >&2; exit 1; }
expected=$(awk '{print $1; exit}' "$tar.sha512")
if command -v sha512sum >/dev/null; then actual=$(sha512sum "$tar" | awk '{print $1}'); else actual=$(shasum -a 512 "$tar" | awk '{print $1}'); fi
[[ "$expected" == "$actual" ]] || { echo "SHA-512 mismatch for $tar" >&2; exit 1; }
echo "$actual" > "$tar.sha512.verified"
tar xzf "$tar"
echo "$PWD/subversion-$ver"
