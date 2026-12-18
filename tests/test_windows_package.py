"""Exercise Windows asset creation and strict release checks without running DLLs."""
from pathlib import Path
import struct
import subprocess
import sys
import os
import tempfile
import unittest
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from windows_notices import PORTS, collect
from verify_archive import verify

VERSION = "1.15.0"
COMMIT = "a" * 40
RUN = "42"
VCPKG = "b" * 40
PLATFORM = "windows-x86_64"


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        run_dir = tempfile.TemporaryDirectory()
        self.addCleanup(run_dir.cleanup)
        self.home = Path(run_dir.name)
        self.stage = self.home / "stage"
        self.stage.mkdir()
        self.installed = self.home / "installed"
        self.native = self.stage / "native"
        self.native.mkdir()
        self.bin = self.installed / "x64-windows/bin"
        self.bin.mkdir(parents=True)
        info = self.installed / "vcpkg/info"
        info.mkdir(parents=True)
        (self.stage / "vcpkg-commit.txt").write_text(VCPKG + "\n")
        self.status_file = self.installed / "vcpkg/status"
        with self.status_file.open("w") as status:
            for port in PORTS:
                status.write(f"Package: {port}\nVersion: 1.0\nPort-Version: 2\n"
                             f"Architecture: x64-windows\nStatus: install ok installed\n\n")
                name = f"{port}.dll"
                (info / f"{port}_1.0_x64-windows.list").write_text(f"x64-windows/bin/{name}\n")
                (self.bin / name).write_bytes(self.dll())
                (self.native / name).write_bytes(self.dll())
                share = self.installed / f"x64-windows/share/{port}"
                share.mkdir(parents=True)
                (share / "copyright").write_text(f"{port} licence\n")
        (self.native / "libsvnjavahl-1.dll").write_bytes(self.dll())
        (self.native / "libsvn_client-1.dll").write_bytes(self.dll())
        self.src = self.home / "src"
        self.src.mkdir()
        (self.src / "LICENSE").write_text("Original Subversion license\n")
        (self.src / "NOTICE").write_text("Original Subversion notice\n")
        self.jar = self.stage / "svn-javahl.jar"
        self.out = self.home / "dist"
        self.asset = self.out / f"javahl-{VERSION}-{PLATFORM}.zip"

    @staticmethod
    def dll(machine=0x8664):
        data = bytearray(128)
        data[:2] = b"MZ"
        struct.pack_into("<I", data, 60, 64)
        struct.pack_into("<4sH16xHH", data, 64, b"PE\0\0", machine, 0x2000, 0x20B)
        return data

    def make_archive(self, missing_manifest=False):
        collect(self.installed, self.stage)
        with ZipFile(self.jar, "w") as z:
            z.writestr("META-INF/MANIFEST.MF",
                       "Manifest-Version: 1.0\n" if missing_manifest else
                       f"Manifest-Version: 1.0\nBundle-ManifestVersion: 2\n"
                       f"Bundle-SymbolicName: org.apache.subversion.javahl\nBundle-Version: {VERSION}\n\n")
            z.writestr("org/apache/subversion/javahl/SVNClient.class", b"fixture")
        provenance = self.stage / "PROVENANCE.md"
        provenance.write_text(f"# JavaHL {VERSION} ({PLATFORM})\n"
                              f"SHA-512 `{'c' * 128}`\n"
                              f"Built by: fixture @ {COMMIT}, workflow run {RUN}\n",
                              encoding="utf-8")
        subprocess.run([sys.executable, str(SCRIPTS / "package.py"), "--version", VERSION,
                        "--platform", PLATFORM, "--src", str(self.src), "--jar", str(self.jar),
                        "--native", str(self.native), "--provenance", str(provenance),
                        "--out", str(self.out)], check=True, capture_output=True, env={**os.environ, "GITHUB_ACTIONS": "false"})

    def test_accepts_valid_archive_and_preserves_license(self):
        self.make_archive()
        verify(self.asset, VERSION, PLATFORM, COMMIT, RUN)
        with ZipFile(self.asset) as z:
            self.assertTrue(z.read("LICENSE").startswith((self.src / "LICENSE").read_bytes()))
            self.assertIn(b"apr 1.0#2", z.read("LICENSE"))
            self.assertIn(b"Windows distribution", z.read("NOTICE"))

    def test_missing_osgi_identity(self):
        self.make_archive(missing_manifest=True)
        with self.assertRaisesRegex(ValueError, "manifest"):
            verify(self.asset, VERSION, PLATFORM, COMMIT, RUN)

    def test_wrong_dll_cpu(self):
        (self.native / "libsvnjavahl-1.dll").write_bytes(self.dll(0xAA64))
        self.make_archive()
        with self.assertRaisesRegex(ValueError, "AMD64"):
            verify(self.asset, VERSION, PLATFORM, COMMIT, RUN)

    def test_unowned_third_party_dll(self):
        (self.bin / "extra.dll").write_bytes(self.dll())
        with self.assertRaisesRegex(ValueError, "do not match"):
            collect(self.installed, self.stage)

    def test_windows_requires_each_dependency_license(self):
        (self.installed / "x64-windows/share/openssl/copyright").write_text("")
        with self.assertRaisesRegex(ValueError, "empty vcpkg copyright"):
            collect(self.installed, self.stage)

    def test_wrong_commit_and_tamper(self):
        self.make_archive()
        with self.assertRaisesRegex(ValueError, "wrong build commit"):
            verify(self.asset, VERSION, PLATFORM, "d" * 40, RUN)
        with ZipFile(self.asset) as z:
            entries = {n: z.read(n) for n in z.namelist()}
        entries["native/libsvn_client-1.dll"] += b"changed"
        with ZipFile(self.asset, "w") as z:
            for name, data in entries.items():
                z.writestr(name, data)
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            verify(self.asset, VERSION, PLATFORM, COMMIT, RUN)


if __name__ == "__main__":
    unittest.main()
