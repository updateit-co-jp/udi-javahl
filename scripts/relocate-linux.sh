#!/usr/bin/env bash
# Make native libraries resolve their libsvn_* siblings from their own directory ($ORIGIN),
# then print the external (OS-provided) dependencies for PROVENANCE.md.
set -euo pipefail
native=${1:?native dir}
for f in "$native"/*.so*; do patchelf --force-rpath --set-rpath '$ORIGIN' "$f"; done
echo "### Dynamic dependencies not shipped in this archive (supplied by the OS)"
for f in "$native"/*.so*; do readelf -d "$f" | awk '/NEEDED/{gsub(/[\[\]]/,"",$5); print $5}'; done \
    | sort -u | grep -v -E '^(libsvn_.*-1\.so\.0|libsvnjavahl-1\.so)$'
echo "### Highest glibc / libstdc++ symbol versions required"
for f in "$native"/*.so*; do objdump -T "$f" | grep -o -E 'GLIBC_[0-9.]+|GLIBCXX_[0-9.]+|CXXABI_[0-9.]+' ; done | sort -uV | tail -6
