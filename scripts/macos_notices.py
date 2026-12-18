"""Record license sources and ownership for each non-Subversion dylib."""
import hashlib
import re
from pathlib import Path

NOTICE_NAME = re.compile(r"(LICENSE|NOTICE|COPYING|COPYRIGHT)(?:[._-].*)?", re.IGNORECASE)


def documents(package):
    docs = set()
    for directory in (package, package / "share", package / "share/doc"):
        if directory.is_dir():
            docs.update(p for p in (*directory.iterdir(), *directory.glob("*/*"))
                        if NOTICE_NAME.fullmatch(p.name) and p.is_file()
                        and p.resolve().is_relative_to(package))
    return sorted(docs)


def sqlite_notice(keg):
    # Some SQLite kegs do not contain a separate LICENSE. Preserve the source
    # header from this exact keg, including its public-domain dedication.
    for directory in (keg / "include", keg / "include/sqlite3"):
        header = directory / "sqlite3.h"
        if header.is_file() and header.resolve().is_relative_to(keg):
            data = header.read_bytes()
            declaration, end, _ = data.partition(b"*/")
            lower = declaration.lower()
            if end and (b"public domain" in lower
                        or (b"the author disclaims copyright to this source code" in lower
                            and b"here is a blessing:" in lower)):
                return "include/sqlite3.h (initial notice)", declaration + end + b"\n"
    raise ValueError("SQLite package has no captured license record or header dedication")


def owner(source, cellar, stage):
    if source.is_relative_to(cellar):
        formula, version, *_ = source.relative_to(cellar).parts
        keg = cellar / formula / version
        label = f"Homebrew {formula} {version}"
        docs = [(str(p.relative_to(keg)), p.read_bytes()) for p in documents(keg)]
        if not docs and formula.split("@")[0] == "sqlite":
            docs = [sqlite_notice(keg)]
        return label, docs, "Homebrew keg"
    if source.is_relative_to(stage / "_serf"):
        (serf,) = (stage / "serf-src").glob("serf-*/")
        version = serf.name.removeprefix("serf-")
        if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
            raise ValueError("invalid Apache Serf source version")
        archive = serf.with_name(serf.name + ".tar.bz2")
        expected = archive.with_name(archive.name + ".sha512").read_text().split()[0]
        if hashlib.sha512(archive.read_bytes()).hexdigest() != expected:
            raise ValueError("Apache Serf source SHA-512 mismatch")
        docs = [(name, (serf / name).read_bytes()) for name in ("LICENSE", "NOTICE")]
        return (f"Apache Serf {version}", docs,
                f"upstream source SHA-512 `{expected}`; build replaces direct ASN1_STRING fields with OpenSSL accessors")
    raise ValueError(f"no reviewed origin for bundled dylib: {source.name}")


def write_inventory(native, sources, cellar):
    stage = native.parent
    if not sources:
        raise ValueError("expected macOS dependency ownership records")
    bundled = {p.name for p in native.glob("*.dylib") if not p.name.startswith("libsvn")}
    if bundled != set(sources):
        raise ValueError("macOS dependency ownership does not match the bundled dylibs")
    packages = {}
    for dll, source in sources.items():
        label, docs, origin = owner(source.resolve(strict=True), cellar, stage)
        if not docs or any(not contents.strip() for _, contents in docs):
            raise ValueError(f"missing upstream license records for {label}")
        packages.setdefault(label, ([], docs, origin))[0].append(dll)
    lines = ["### macOS dependency builds", ""]
    with (stage / "macos-dependency-licenses.txt").open("wb") as out:
        for label, (libs, docs, origin) in sorted(packages.items()):
            lines.append(f"- {label}: {', '.join(sorted(libs))}; {origin}")
            for filename, contents in docs:
                out.write(f"\n--- {label} ({filename}) ---\n\n".encode())
                out.write(contents)
                out.write(b"\n")
    (stage / "macos-dependencies.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
