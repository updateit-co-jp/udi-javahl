"""Portable fixtures for macOS bundle copyright collection and packaging."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from macos_notices import write_inventory
from verify_archive import verify


class MacLicenseTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.stage = self.tmp / "stage"
        self.native = self.stage / "native"
        self.native.mkdir(parents=True)
        (self.native / "libsvnjavahl-1.dylib").write_bytes(b"synthetic JNI")
        self.cellar = self.tmp / "Cellar"
        self.sources = {}

    def onekeg(self, package, version, dylib, notice=None):
        keg = self.cellar / package / version
        (keg / "lib").mkdir(parents=True, exist_ok=True)
        source = keg / "lib" / dylib
        source.write_bytes(b"synthetic dylib")
        if notice is not None:
            (keg / "LICENSE.txt").write_bytes(notice)
        (self.native / dylib).write_bytes(source.read_bytes())
        self.sources[dylib] = source
        return keg

    def serf(self, good_hash=True):
        root = self.stage / "serf-src/serf-1.3.10"
        root.mkdir(parents=True)
        for f in ("LICENSE", "NOTICE"):
            (root / f).write_text(f"Original Serf {f}\n")
        t = root.with_name(root.name + ".tar.bz2")
        t.write_bytes(b"synthetic Serf source archive")
        actual = hashlib.sha512(t.read_bytes()).hexdigest()
        t.with_name(t.name + ".sha512").write_text((actual if good_hash else "0" * 128) + "\n")
        l = self.stage / "_serf/lib/libserf-1.dylib"
        l.parent.mkdir(parents=True)
        l.write_bytes(b"synthetic bundled Serf dylib")
        (self.native / l.name).write_bytes(l.read_bytes())
        self.sources[l.name] = l

    def write(self):
        write_inventory(self.native, self.sources, self.cellar)

    def test_real_owner_documents_are_not_rewritten(self):
        self.onekeg("apr-util", "1.6.3", "libaprutil-1.dylib", b"APR original\r\n")
        self.onekeg("openssl@4", "4.2.3", "libssl.4.dylib", b"OpenSSL original\n")
        sqlite = self.onekeg("sqlite", "3.54.1", "libsqlite3.dylib")
        (sqlite / "include").mkdir()
        (sqlite / "include/sqlite3.h").write_bytes(b"/* First notice. Public domain. */\n\nunrelated")
        self.serf()
        self.write()
        licenses = (self.stage / "macos-dependency-licenses.txt").read_bytes()
        for b in (b"APR original\r\n", b"OpenSSL original", b"First notice. Public domain.",
                  b"Original Serf LICENSE", b"Original Serf NOTICE"):
            self.assertIn(b, licenses)
        self.assertNotIn(b"unrelated", licenses)
        provenance = (self.stage / "macos-dependencies.md").read_text()
        self.assertIn("OpenSSL accessors", provenance)
        self.assertIn("Homebrew openssl@4 4.2.3: libssl.4.dylib", provenance)

    def test_sqlite_canonical_source_header_without_license_file(self):
        sqlite = self.onekeg("sqlite", "3.54.1", "libsqlite3.dylib")
        (sqlite / "include").mkdir()
        header = (b"/* The author disclaims copyright to this source code. In place of a legal notice, "
                  b"here is a blessing: */")
        (sqlite / "include/sqlite3.h").write_bytes(header + b"\nnot part of the notice")
        self.write()
        notice = (self.stage / "macos-dependency-licenses.txt").read_bytes()
        self.assertIn(header, notice)
        self.assertNotIn(b"not part of the notice", notice)

    def test_rejects_missing_keg_license(self):
        self.onekeg("openssl@3", "3.5.10", "libssl.3.dylib")
        with self.assertRaisesRegex(ValueError, "missing upstream license"):
            self.write()

    def test_rejects_unknown_origin(self):
        l = self.tmp / "mystery.dylib"
        l.write_bytes(b"unknown")
        (self.native / l.name).write_bytes(b"unknown")
        self.sources[l.name] = l
        with self.assertRaisesRegex(ValueError, "no reviewed origin"):
            self.write()

    def test_rejects_incomplete_inventory(self):
        self.onekeg("apr", "1.7.6", "libapr-1.dylib", b"original")
        (self.native / "extra.dylib").write_bytes(b"unknown")
        with self.assertRaisesRegex(ValueError, "does not match"):
            self.write()

    def test_rejects_modified_serf_source(self):
        self.serf(good_hash=False)
        with self.assertRaisesRegex(ValueError, "Serf source SHA-512 mismatch"):
            self.write()

    def test_macos_archive_requires_notices_and_passes_with_originals(self):
        self.onekeg("apr", "1.7.6", "libapr-1.dylib", b"original APR license")
        self.write()
        original = self.tmp / "src"
        original.mkdir()
        (original / "LICENSE").write_bytes(b"original SVN license")
        (original / "NOTICE").write_bytes(b"original SVN notice")
        jar = self.stage / "svn-javahl.jar"
        jar.write_bytes(b"synthetic API jar")
        provenance = self.stage / "PROVENANCE.md"
        version, platform, commit, run = "1.15.0", "macos-aarch64", "a"*40, "44"
        provenance.write_text(f"# JavaHL {version} ({platform})\nSHA-512 `{'a'*128}`\n"
                              f"@ {commit}, workflow run {run}\n")
        args = [sys.executable, str(SCRIPTS/"package.py"), "--version", version,
                "--platform", platform, "--src", str(original), "--jar", str(jar),
                "--native", str(self.native), "--provenance", str(provenance), "--out", str(self.tmp/"dist")]
        env = {**os.environ, "GITHUB_ACTIONS":"true", "GITHUB_SHA":commit, "GITHUB_RUN_ID":run}
        subprocess.run(args, check=True, env=env, capture_output=True)
        target = self.tmp/"dist"/f"javahl-{version}-{platform}.zip"
        verify(target, version, platform, commit, run)
        with ZipFile(target) as z:
            entries = {n:z.read(n) for n in z.namelist()}
        self.assertTrue(entries["LICENSE"].startswith(b"original SVN license"))
        self.assertIn(b"original APR license", entries["LICENSE"])
        entries["LICENSE"] = b"Bundled macOS dependencies (no APR record)"
        with ZipFile(target, "w") as z:
            for n,d in entries.items():z.writestr(n,d)
        with self.assertRaisesRegex(ValueError, "missing upstream license"):
            verify(target, version, platform, commit, run)
