#!/usr/bin/env python3
"""Recursive DT_NEEDED closure check for VNDK 33 donor candidates.

Checks two things the static per-file screen in audit-vndk32-donor.py
and port-m11-vendor.yml do not check:

1. Conflict with the VNDK 33 APEX. Every vendor-shipped library (base
   or staged donor) whose SONAME or filename appears in the LL-NDK or
   VNDK-SP list for VNDK 33 (tools/vndk33-configs/) is a conflict: the
   linker namespace routes that name to the APEX, so a vendor copy
   under the same name is never used and is not a port of anything.
   This check applies to the whole vendor tree, not just the staged
   candidates, and fails the build (non-zero exit) when it finds one.

2. Dependency closure for each staged candidate. Every DT_NEEDED entry
   must resolve to: the LL-NDK/VNDK-SP set (supplied by the APEX at
   runtime), another library already in the merged vendor tree, or a
   name passed via --system-provides (confirmed present on the target
   GSI's /system or /product). Anything else is reported as
   unresolved. This is NOT auto-rejected and does NOT fail the build,
   because this script has no visibility into the target system image
   unless told: an unresolved name is a required manual check against
   the actual GSI before the candidate can be treated as a
   compatibility piece, not a verdict on its own.

No ABI compatibility, symbol versioning or SELinux judgement is made
here; run audit-vndk32-donor.py's per-file screen first. This script
only checks presence by name.

A file that fails to parse as ELF (readelf errors, truncated,
corrupt, or not actually ELF despite the .so name) is never a crash:
it is recorded in the report under "unreadable" and otherwise
skipped, so one bad file cannot take down the whole check.
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONFIGS = pathlib.Path(__file__).resolve().parent / "vndk33-configs"

ABI_DIRS = {"lib": "arm", "lib64": "arm64"}

NEEDED_RE = re.compile(r"\(NEEDED\)\s+Shared library: \[([^\]]+)\]")
SONAME_RE = re.compile(r"\(SONAME\)\s+Library soname: \[([^\]]+)\]")


def load(name):
    return set((CONFIGS / name).read_text().split())


def apex_set(abi):
    # vndksp.libraries.txt is identical content for arm and arm64 at VNDK 33.
    return load(f"llndk.{abi}.txt") | load("vndksp.txt")


def is_elf(path):
    try:
        with path.open("rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def dynamic(path):
    """readelf -d output, or None if the file can't be parsed as ELF.

    Never raises: a file that is ELF-magic but truncated, stripped of
    its dynamic section, or otherwise unreadable by readelf is treated
    as unreadable rather than crashing the whole check.
    """
    try:
        r = subprocess.run(
            ["readelf", "-d", str(path)], capture_output=True, text=True, timeout=20
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    return r.stdout


def needed(path):
    out = dynamic(path)
    return NEEDED_RE.findall(out) if out is not None else []


def soname(path):
    out = dynamic(path)
    if out is not None:
        m = SONAME_RE.search(out)
        if m:
            return m.group(1)
    return path.name


def vendor_index(lib_dir):
    by_name, unreadable = {}, []
    for p in sorted(lib_dir.rglob("*.so")):
        if p.is_symlink() or not p.is_file():
            continue
        if not is_elf(p):
            unreadable.append(str(p))
            continue
        by_name[soname(p)] = p
        by_name.setdefault(p.name, p)
    return by_name, unreadable


def closure(start, vendor_by_name, apex, system_provides):
    missing, seen, stack = set(), set(), [start]
    while stack:
        p = stack.pop()
        if p in seen:
            continue
        seen.add(p)
        for name in needed(p):
            if name in apex or name in system_provides:
                continue
            nxt = vendor_by_name.get(name)
            if nxt is not None:
                stack.append(nxt)
            else:
                missing.add(name)
    return missing


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("vendor_tree", type=pathlib.Path,
                     help="merged vendor tree (base + staged donor libs already applied) to check")
    ap.add_argument("report", type=pathlib.Path)
    ap.add_argument("--candidate", action="append", default=[],
                     help="path of a staged donor library, relative to vendor_tree (e.g. lib64/libfoo.so); repeatable")
    ap.add_argument("--system-provides", type=pathlib.Path,
                     help="newline-delimited library names confirmed present on the target GSI's /system or /product; "
                          "without this, any dependency not met by the vendor tree or the APEX is reported unresolved")
    args = ap.parse_args()

    system_provides = set()
    if args.system_provides:
        system_provides = {
            line.strip() for line in args.system_provides.read_text().splitlines()
            if line.strip() and not line.startswith("#")
        }

    report = {
        "conflicts": [],
        "candidates": [],
        "unreadable": [],
        "system_provides_supplied": bool(args.system_provides),
        "note": "a candidate with unresolved_names is not rejected; it is a required manual check against the "
                "target GSI's /system and /product before it can be treated as a compatibility piece. "
                "a path listed under unreadable could not be parsed as ELF and was skipped, not rejected.",
    }

    indexes = {}
    for dirname, abi in ABI_DIRS.items():
        d = args.vendor_tree / dirname
        if not d.is_dir():
            continue
        apex = apex_set(abi)
        by_name, unreadable = vendor_index(d)
        indexes[dirname] = (abi, apex, by_name)
        report["unreadable"].extend(unreadable)
        for name, p in by_name.items():
            if name in apex:
                report["conflicts"].append({
                    "path": str(p.relative_to(args.vendor_tree)),
                    "name": name,
                    "reason": "vendor ships a library the VNDK 33 APEX already provides for this ABI; "
                              "the linker namespace will not use this copy regardless of its contents",
                })

    for rel in args.candidate:
        dirname = rel.split("/", 1)[0]
        info = indexes.get(dirname)
        p = args.vendor_tree / rel
        if info is None or not p.is_file():
            report["candidates"].append({"path": rel, "error": "not under lib/ or lib64/, or file missing"})
            continue
        if not is_elf(p):
            report["candidates"].append({"path": rel, "error": "not parseable as ELF"})
            continue
        abi, apex, by_name = info
        missing = closure(p, by_name, apex, system_provides)
        report["candidates"].append({
            "path": rel,
            "abi": abi,
            "resolved": not missing,
            "unresolved_names": sorted(missing),
        })

    args.report.write_text(json.dumps(report, indent=2) + "\n")
    conflict_count = len(report["conflicts"])
    unresolved_count = sum(1 for c in report["candidates"] if c.get("unresolved_names"))
    print(f"VNDK 33 APEX conflicts: {conflict_count}")
    print(f"Candidates with unresolved dependencies (manual check against target GSI required): {unresolved_count}")
    if report["unreadable"]:
        print(f"Skipped {len(report['unreadable'])} .so path(s) that did not parse as ELF (see report)", file=sys.stderr)
    if conflict_count:
        print("Failing: a vendor-shipped library conflicts with the VNDK 33 APEX namespace.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
