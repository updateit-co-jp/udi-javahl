"""Collect copyright and provenance for DLLs in the isolated vcpkg install."""
import argparse
import re
from pathlib import Path

PORTS = ("apr", "apr-util", "expat", "openssl", "serf", "sqlite3", "zlib")
TRIPLET = "x64-windows"


def read_ports(root):
    records = (root / "vcpkg/status").read_text(encoding="utf-8")
    ports = {}
    for paragraph in records.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in paragraph.splitlines() if ": " in line)
        if ("Feature" in fields or fields.get("Architecture") != TRIPLET
                or fields.get("Status") != "install ok installed"):
            continue
        port = fields["Package"]
        version = fields.get("Version", "")
        if fields.get("Port-Version", "0") != "0":
            version += "#" + fields["Port-Version"]
        if port in ports or not version:
            raise ValueError(f"duplicate package or missing version: {port}")
        ports[port] = version
    return ports


def collect(root, stage):
    commit = (stage / "vcpkg-commit.txt").read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("missing pinned vcpkg commit")
    ports = read_ports(root)
    if not set(PORTS) <= set(ports):
        raise ValueError(f"missing vcpkg package records: {sorted(set(PORTS) - set(ports))}")
    dlls = {p.name.lower() for p in (root / TRIPLET / "bin").glob("*.dll")}
    owners = {}
    for listing in sorted((root / "vcpkg/info").glob(f"*_{TRIPLET}.list")):
        port = listing.name.split("_", 1)[0]
        if port not in ports:
            raise ValueError(f"manifest for unknown package: {port}")
        for line in listing.read_text(encoding="utf-8").splitlines():
            if not line.startswith(f"{TRIPLET}/bin/") or not line.lower().endswith(".dll"):
                continue
            name = line.rsplit("/", 1)[-1].lower()
            # Packages listed here have reviewed notices. Fail closed for new DLL owners.
            if port not in PORTS or name in owners:
                raise ValueError(f"unreviewed or duplicate DLL ownership: {name} ({port})")
            owners[name] = port
    if not dlls or set(owners) != dlls:
        raise ValueError("vcpkg DLL files do not match package manifests")
    if set(owners.values()) != set(PORTS):
        raise ValueError("expected an installed DLL for each reviewed dependency")

    with (stage / "windows-dependencies.md").open("w", encoding="utf-8") as provenance, (
            stage / "windows-dependency-licenses.txt").open("wb") as licenses:
        provenance.write("### Windows dependency builds\n\n"
                         f"- vcpkg port tree commit: `{commit}`\n"
                         f"- vcpkg triplet: `{TRIPLET}`\n")
        for port in PORTS:
            files = ", ".join(sorted(n for n, owner in owners.items() if owner == port))
            copyright_file = root / TRIPLET / "share" / port / "copyright"
            copyright_data = copyright_file.read_bytes()
            if not copyright_data.strip():
                raise ValueError(f"empty vcpkg copyright record: {port}")
            display = f"{port} {ports[port]}"
            provenance.write(f"- {display}: {files}\n")
            licenses.write(f"\n--- {display} (vcpkg share/{port}/copyright) ---\n\n".encode())
            licenses.write(copyright_data)
            licenses.write(b"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installed", type=Path)
    parser.add_argument("stage", type=Path)
    opts = parser.parse_args()
    collect(opts.installed, opts.stage)
