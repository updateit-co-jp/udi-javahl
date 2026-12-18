"""Verify packaged bytes, build provenance and the Windows JavaHL API identity."""
import argparse
import hashlib
import io
import re
import struct
from pathlib import Path
from zipfile import ZipFile

from windows_notices import PORTS

PLATFORMS = ("linux-x86_64", "linux-aarch64", "macos-aarch64", "macos-x86_64", "windows-x86_64")
DOCS = {"LICENSE", "NOTICE", "PROVENANCE.md", "SHA256SUMS"}
JAR = "lib/svn-javahl.jar"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify(archive, version, platform, commit, run):
    require(archive.name == f"javahl-{version}-{platform}.zip", "wrong asset filename")
    with ZipFile(archive) as z:
        names = z.namelist()
        require(len(names) == len({n.casefold() for n in names}), "duplicate ZIP paths")
        payload = set(names) - DOCS
        native = payload - {JAR}
        require(DOCS <= set(names) and all(z.read(n).strip() for n in DOCS), "missing release document")
        require(JAR in payload and native and all(re.fullmatch(r"native/[A-Za-z0-9_.+-]+", n)
                                                 for n in native), "unexpected archive members")
        provenance = z.read("PROVENANCE.md").decode().replace("\r\n", "\n")
        require(provenance.startswith(f"# JavaHL {version} ({platform})\n"),
                "wrong provenance version or target")
        require(f"@ {commit}, workflow run {run}\n" in provenance, "wrong build commit or run")
        require(re.search(r"SHA-512 `[0-9a-f]{128}`", provenance), "missing upstream SHA-512")
        hashes = {}
        for line in z.read("SHA256SUMS").decode().splitlines():
            m = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
            require(m and m[2] not in hashes, "invalid or duplicate SHA256SUMS entry")
            hashes[m[2]] = m[1]
        require(set(hashes) == payload, "SHA256SUMS must cover exactly the payload")
        require(all(hashlib.sha256(z.read(n)).hexdigest() == h for n, h in hashes.items()),
                "payload SHA-256 mismatch")

        if platform.startswith("macos-"):
            require("native/libsvnjavahl-1.dylib" in native, "missing canonical macOS JavaHL JNI")
            notice = z.read("LICENSE")
            require(b"Bundled macOS dependencies" in notice
                    and "### macOS dependency builds" in provenance, "missing macOS dependency records")
            listed = set()
            for line in provenance.splitlines():
                if line.startswith(("- Homebrew ", "- Apache Serf ")):
                    label, sep, item = line[2:].partition(": ")
                    libs, origin_sep, _ = item.partition("; ")
                    require(sep and origin_sep and f"--- {label} (".encode() in notice,
                            f"missing upstream license for {label}")
                    for library in libs.split(", "):
                        require(re.fullmatch(r"[A-Za-z0-9_.+-]+\.dylib", library)
                                and library not in listed, "invalid macOS dependency ownership")
                        listed.add(library)
            require(listed, "missing macOS dependency rows")
            require(listed == {n.removeprefix("native/") for n in native if not n.startswith("native/libsvn")},
                    "macOS dependency inventory does not match the ZIP")

        # Windows has a specific JAR manifest contract and packages only PE32+ DLLs.
        if platform == "windows-x86_64":
            require({"native/libsvnjavahl-1.dll", "native/libsvn_client-1.dll"} <= native,
                    "missing JavaHL JNI or libsvn_client")
            with ZipFile(io.BytesIO(z.read(JAR))) as j:
                require(j.namelist().count("META-INF/MANIFEST.MF") == 1, "missing or duplicate manifest")
                head = j.read("META-INF/MANIFEST.MF").decode().replace("\r\n", "\n").split("\n\n")[0]
                fields = [line.split(": ", 1) for line in head.splitlines() if ": " in line]
                manifest = {k.lower(): v for k, v in fields}
                require(len(fields) == len(manifest), "duplicate manifest attributes")
                for key, val in {"bundle-manifestversion": "2",
                                 "bundle-symbolicname": "org.apache.subversion.javahl",
                                 "bundle-version": version}.items():
                    require(manifest.get(key) == val, f"incorrect Windows manifest field: {key}")
                require(j.namelist().count("org/apache/subversion/javahl/SVNClient.class") == 1,
                        "missing JavaHL API class")
            for name in native:
                require(name.endswith(".dll"), "unexpected non-DLL Windows payload")
                data = z.read(name)
                require(len(data) >= 64 and data[:2] == b"MZ", f"invalid DLL: {name}")
                offset, = struct.unpack_from("<I", data, 60)
                require(offset + 26 <= len(data), f"invalid PE offset: {name}")
                sig, machine, flags, magic = struct.unpack_from("<4sH16xHH", data, offset)
                require(sig == b"PE\0\0" and machine == 0x8664 and flags & 0x2000 and magic == 0x20B,
                        f"not an AMD64 PE32+ DLL: {name}")
            licenses = z.read("LICENSE")
            for port in PORTS:
                require(f"(vcpkg share/{port}/copyright)".encode() in licenses
                        and re.search(rf"(?m)^- {re.escape(port)} \S+: ", provenance),
                        f"missing Windows copyright or build provenance for {port}")
    print(f"{archive}: verified {len(payload)} payload members")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("version")
    p.add_argument("platform", choices=PLATFORMS)
    p.add_argument("commit")
    p.add_argument("run")
    a = p.parse_args()
    try:
        verify(a.archive, a.version, a.platform, a.commit, a.run)
    except (OSError, ValueError) as error:
        p.exit(1, f"{a.archive}: {error}\n")
