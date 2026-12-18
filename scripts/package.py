#!/usr/bin/env python3
"""Assemble the per-OS release ZIP consumed by udi-subclipse.

Layout (the contract with udi-subclipse's releng/javahl/fetch-javahl.sh):
    lib/svn-javahl.jar
    native/<JNI + libsvn + bundled libs>
    LICENSE, NOTICE, PROVENANCE.md, SHA256SUMS   (SHA256SUMS covers lib/ and native/)
"""
import argparse, hashlib, os, shutil, sys, zipfile

from verify_archive import verify
from pathlib import Path

def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--version", required=True)
    a.add_argument("--platform", required=True, help="e.g. linux-x86_64")
    a.add_argument("--src", required=True, type=Path, help="Subversion source dir (LICENSE/NOTICE)")
    a.add_argument("--jar", required=True, type=Path)
    a.add_argument("--native", required=True, type=Path, help="dir with JNI + libs")
    a.add_argument("--provenance", required=True, type=Path)
    a.add_argument("--out", required=True, type=Path)
    o = a.parse_args()

    os_name = o.platform.partition("-")[0]
    records = os_name in ("windows", "macos")
    licenses = o.jar.with_name(f"{os_name}-dependency-licenses.txt")
    dependencies = o.jar.with_name(f"{os_name}-dependencies.md")
    if records and not all(p.is_file() and p.read_bytes().strip()
                           for p in (licenses, dependencies)):
        a.error(f"{os_name} build is missing its dependency copyright records or inventory")

    root = o.out / f"javahl-{o.version}-{o.platform}"
    shutil.rmtree(root, ignore_errors=True)
    (root / "lib").mkdir(parents=True)
    shutil.copy2(o.jar, root / "lib" / "svn-javahl.jar")
    shutil.copytree(o.native, root / "native", symlinks=False)
    shutil.copy2(o.src / "LICENSE", root / "LICENSE")
    shutil.copy2(o.src / "NOTICE", root / "NOTICE")
    if records:
        with (root / "LICENSE").open("ab") as dest:
            title = "Windows" if os_name == "windows" else "macOS"
            dest.write(f"\n\nBundled {title} dependencies (upstream copyright and license records)\n".encode())
            dest.write(licenses.read_bytes())
        with (root / "NOTICE").open("ab") as dest:
            dest.write(f"\n\nThis {title} distribution includes separately licensed dependencies.\n".encode()
                       + b"See their copyright and license records in LICENSE and versions in PROVENANCE.md.\n")
    shutil.copy2(o.provenance, root / "PROVENANCE.md")
    if records:
        with (root / "PROVENANCE.md").open("ab") as dest:
            dest.write(b"\n")
            dest.write(dependencies.read_bytes())
            if os_name == "windows":
                dest.write(b"\n- Windows operation: this build does not add Authenticode signatures.\n")
            else:
                dest.write(b"\n- macOS operation: ad-hoc signatures were verified; no notarization.\n")
    files = sorted(p for d in ("lib", "native") for p in (root / d).rglob("*") if p.is_file())
    if not files or not any(p.parent.name == "native" for p in files):
        sys.exit("no native files to package")
    (root / "SHA256SUMS").write_text(
        "".join(f"{sha256(p)}  {p.relative_to(root).as_posix()}\n" for p in files))

    zpath = o.out / f"javahl-{o.version}-{o.platform}.zip"
    with zipfile.ZipFile(zpath, "x", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(root.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(root).as_posix())
    # Validate against the real dispatch identity before an existing CI run uploads assets.
    # Local packaging can still be validated explicitly with verify_archive.py.
    if os.environ.get("GITHUB_ACTIONS") == "true":
        verify(zpath, o.version, o.platform, os.environ["GITHUB_SHA"], os.environ["GITHUB_RUN_ID"])
    print(zpath)

if __name__ == "__main__":
    main()
