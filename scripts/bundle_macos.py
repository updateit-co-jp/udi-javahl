#!/usr/bin/env python3
"""Bundle non-system dylibs next to the JNI and rewrite load commands to @loader_path.

Anything under /usr/lib or /System is a macOS system library and is referenced in place
(it is not copied, per the Apple SDK/OS license). Everything else (Homebrew apr, serf, ...) is
copied into the native dir. Binaries are ad-hoc re-signed because install_name_tool invalidates
signatures (required on arm64). Build-time RPATHs are removed after rewriting dependencies.
"""
import os, re, shutil, subprocess, sys
from pathlib import Path

from macos_notices import write_inventory

native = Path(sys.argv[1]).resolve()
SYSTEM = ("/usr/lib/", "/System/")

def deps(p):
    out = subprocess.check_output(["otool", "-L", str(p)], text=True).splitlines()[1:]
    return [l.split()[0] for l in out]

def rpaths(p):
    out = subprocess.check_output(["otool", "-l", str(p)], text=True)
    return re.findall(r"^\s*cmd LC_RPATH\n[ \t]*cmdsize \d+\n[ \t]*path (.+) \(offset \d+\)$",
                      out, re.MULTILINE)

def find(name_ref, owner):
    base = os.path.basename(name_ref)
    if name_ref.startswith("/") and os.path.exists(name_ref):
        return Path(name_ref).resolve()
    brew = subprocess.check_output(["brew", "--prefix"], text=True).strip()
    for d in [Path(brew) / "lib", *Path(brew, "opt").glob("*/lib"), owner.parent]:
        if (d / base).exists():
            return (d / base).resolve()
    sys.exit(f"cannot resolve dependency {name_ref} of {owner}")

def libraries():
    return [p for p in native.iterdir() if p.suffix in {".dylib", ".jnilib"}]

queue = libraries()
sources = {}
while queue:
    f = queue.pop()
    install_id = subprocess.check_output(["otool", "-D", str(f)], text=True).splitlines()[1:]
    for ref in deps(f):
        if ref.startswith(SYSTEM) or ref.startswith("@loader_path/"):
            continue
        if ref in install_id:
            continue
        dst = native / os.path.basename(ref)
        if not dst.exists():
            source = find(ref, f)
            if not dst.name.startswith("libsvn"):
                sources[dst.name] = source
            shutil.copy2(source, dst)
            os.chmod(dst, 0o644)
            queue.append(dst)
        subprocess.check_call(["install_name_tool", "-change", ref, "@loader_path/" + dst.name, str(f)])
for f in libraries():
    subprocess.check_call(["install_name_tool", "-id", "@loader_path/" + f.name, str(f)])
    # All non-system loads use @loader_path now. Remove Homebrew build locations
    # from LC_RPATH too, before re-signing the rewritten library.
    for rpath in rpaths(f):
        subprocess.check_call(["install_name_tool", "-delete_rpath", rpath, str(f)])
    subprocess.check_call(["codesign", "--force", "--sign", "-", str(f)])
    subprocess.check_call(["codesign", "--verify", "--strict", str(f)])

print("### Bundled / referenced libraries")
for f in sorted(libraries()):
    if rpaths(f):
        sys.exit(f"{f.name} still has LC_RPATH entries")
    bad = [d for d in deps(f) if not (d.startswith(SYSTEM) or d.startswith("@loader_path/"))]
    if bad:
        sys.exit(f"{f.name} still has non-relocatable references: {bad}")
    print(f"- {f.name}: " + ", ".join(sorted({d for d in deps(f) if d.startswith(SYSTEM)})))

cellar = Path(subprocess.check_output(["brew", "--cellar"], text=True).strip()).resolve(strict=True)
write_inventory(native, sources, cellar)
