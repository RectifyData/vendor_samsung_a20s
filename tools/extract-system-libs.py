#!/usr/bin/env python3
"""Emit a --system-provides list for check-vndk-closure.py from a GSI image.

Takes a system.img (raw ext4/erofs, or Android sparse, or an archive
containing one) or an already-extracted /system directory, and writes
one library SONAME per line for every .so found under lib/ and lib64/
(including product/ and system_ext/ if present inside the same tree,
since a GSI commonly ships product as a separate partition but some
images fold it in). This is the "what does the target system actually
provide" half of the dependency-closure check; the other half
(tools/vndk33-configs/) is the platform-defined LL-NDK/VNDK-SP set.

This script does not judge ABI compatibility, only presence. A name
in the output means some library under that name exists somewhere in
the given system image; it says nothing about its symbol versions.

Usage:
    sudo python3 tools/extract-system-libs.py system.img system-provides.txt
    python3 tools/extract-system-libs.py /path/to/extracted/system system-provides.txt
"""
import argparse
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

SONAME_RE = re.compile(r"\(SONAME\)\s+Library soname: \[([^\]]+)\]")


def soname_or_name(path):
    try:
        out = subprocess.run(
            ["readelf", "-d", str(path)], capture_output=True, text=True, timeout=10
        ).stdout
    except Exception:
        return path.name
    m = SONAME_RE.search(out)
    return m.group(1) if m else path.name


def is_elf(path):
    try:
        with path.open("rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def collect(root, out):
    names = set()
    for sub in ("lib", "lib64", "product/lib", "product/lib64", "system_ext/lib", "system_ext/lib64"):
        d = root / sub
        if not d.is_dir():
            continue
        for p in sorted(d.rglob("*.so")):
            if p.is_symlink() or not p.is_file() or not is_elf(p):
                continue
            names.add(soname_or_name(p))
    out.write_text("\n".join(sorted(names)) + ("\n" if names else ""))
    return len(names)


def mount_and_collect(image, out):
    with tempfile.TemporaryDirectory(prefix="gsi-extract-") as t:
        t = pathlib.Path(t)
        raw = t / "raw.img"
        with image.open("rb") as f:
            magic = f.read(4)
        if magic == b"\x3a\xff\x26\xed":  # Android sparse image
            subprocess.run(["simg2img", str(image), str(raw)], check=True)
        else:
            raw = image
        mnt = t / "mnt"
        mnt.mkdir()
        loop = subprocess.run(
            ["losetup", "--find", "--show", "--read-only", str(raw)],
            check=True, capture_output=True, text=True
        ).stdout.strip()
        try:
            mounted = False
            for fstype in ("ext4", "erofs"):
                r = subprocess.run(
                    ["mount", "-t", fstype, "-o", "ro,noload" if fstype == "ext4" else "ro", loop, str(mnt)],
                    capture_output=True, text=True
                )
                if r.returncode == 0:
                    mounted = True
                    break
            if not mounted:
                raise SystemExit("Could not mount image as ext4 or erofs: " + r.stderr.strip())
            # A GSI's root as mounted IS /system; a full device dump may nest it.
            base = mnt / "system" if (mnt / "system").is_dir() else mnt
            return collect(base, out)
        finally:
            subprocess.run(["umount", str(mnt)], check=False)
            subprocess.run(["losetup", "-d", loop], check=False)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", type=pathlib.Path, help="system.img (raw/sparse) or an extracted /system directory")
    ap.add_argument("out", type=pathlib.Path)
    args = ap.parse_args()

    if not args.source.exists():
        sys.exit(f"No such path: {args.source}")

    if args.source.is_dir():
        base = args.source / "system" if (args.source / "system").is_dir() else args.source
        count = collect(base, args.out)
    else:
        if shutil.which("losetup") is None or shutil.which("mount") is None:
            sys.exit("Mounting an image requires losetup/mount (Linux, root); "
                     "extract the image yourself and pass the directory instead")
        count = mount_and_collect(args.source, args.out)

    print(f"Wrote {count} library names to {args.out}")


if __name__ == "__main__":
    main()
