#!/usr/bin/env python3
"""Inventory a verified newer donor; never modify either source tree."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PROPS = ("default.prop", "build.prop", "etc/build.prop")
def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()
def regular(p):
    return p.is_file() and not p.is_symlink()
def properties(root):
    result = {}
    for rel in PROPS:
        p = root / rel
        if not regular(p):
            continue
        for line in p.read_text(errors="replace").splitlines():
            if re.match(r"^[A-Za-z0-9_.-]+=", line):
                key, value = line.split("=", 1)
                if key in result and result[key] != value and key == "ro.vndk.version":
                    raise RuntimeError("Conflicting donor VNDK properties")
                result[key] = value
    return result
def elf_info(p):
    if not regular(p):
        return None
    with p.open("rb") as f:
        if f.read(4) != b"\x7fELF":
            return None
    header = subprocess.check_output(["readelf", "-h", str(p)], text=True)
    dynamic = subprocess.check_output(["readelf", "-d", str(p)], text=True)
    return {"class": re.search(r"Class:\s+(\S+)", header).group(1),
            "machine": re.search(r"Machine:\s+([^\n]+)", header).group(1).strip(),
            "needed": sorted(set(re.findall(r"\(NEEDED\).*\[([^\]]+)\]", dynamic)))}
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("donor", type=Path)
    ap.add_argument("report", type=Path)
    ap.add_argument("--minimum-vndk", type=int, default=32)
    args = ap.parse_args()
    donor = args.donor.resolve()
    props = properties(donor)
    base = properties(ROOT)
    v = props.get("ro.vndk.version", "")
    if not v.isdigit() or int(v) < args.minimum_vndk:
        raise RuntimeError("Donor fails minimum VNDK: " + repr(v))
    report = {"donor_vndk": int(v), "base_vndk": base.get("ro.vndk.version"),
              "minimum_target_vndk": args.minimum_vndk, "donor_verified_property": True,
              "base_meets_target": base.get("ro.vndk.version", "").isdigit() and int(base["ro.vndk.version"]) >= args.minimum_vndk,
              "boot_verified": False, "imported_files": [],
              "properties": {k: val for k,val in props.items() if any(s in k for s in ("fingerprint","vndk","version.sdk","security_patch","first_api_level"))},
              "configs": [], "elf_candidates": [], "donor_only": [], "base_only": [], "identical_elf": []}
    for directory, subdirs, files in os.walk(donor, followlinks=False):
        subdirs[:] = sorted(d for d in subdirs if not (Path(directory)/d).is_symlink())
        for filename in sorted(files):
            p = Path(directory)/filename
            if not regular(p):
                continue
            rel = p.relative_to(donor)
            dest = ROOT/rel
            if not regular(dest):
                report["donor_only"].append(str(rel))
                continue
            if rel.parts[0] == "etc" and p.suffix in (".xml", ".conf", ".rc", ".policy"):
                a,b = sha(dest),sha(p)
                if a != b:
                    row = {"path": str(rel), "base_sha256": a, "donor_sha256": b, "disposition": "manual review; no automatic replacement"}
                    if p.suffix == ".xml":
                        try:
                            row["base_root"] = ET.parse(dest).getroot().tag
                            row["donor_root"] = ET.parse(p).getroot().tag
                        except ET.ParseError:
                            row["xml_parse_error"] = True
                    report["configs"].append(row)
            elif rel.parts[0] in ("lib", "lib64", "bin"):
                if p.suffix != ".so" and rel.parts[0] != "bin":
                    continue
                if sha(p) == sha(dest):
                    report["identical_elf"].append(str(rel))
                    continue
                a,b = elf_info(dest),elf_info(p)
                if a and b:
                    report["elf_candidates"].append({"path": str(rel), "base":a,"donor":b,
                        "same_architecture": (a["class"],a["machine"])==(b["class"],b["machine"]),
                        "added_dependencies": sorted(set(b["needed"])-set(a["needed"])),
                        "disposition": "ABI, symbol versions, kernel interface and runtime verification required; not imported"})
    for directory in ("bin", "lib", "lib64", "etc", "firmware", "odm"):
        for p in (ROOT / directory).rglob("*"):
            if regular(p) and not regular(donor / p.relative_to(ROOT)):
                report["base_only"].append(str(p.relative_to(ROOT)))
    args.report.write_text(json.dumps(report,indent=2)+"\n")
    print("Verified donor VNDK:", v, "A20s base VNDK:", base.get("ro.vndk.version"))
    print("Changed matching configs:",len(report["configs"]),"changed matching ELF files:",len(report["elf_candidates"]))
    print("Identical ELF candidates:", len(report["identical_elf"]), "donor-only files:", len(report["donor_only"]), "base-only files:", len(report["base_only"]))
    for x in report["elf_candidates"]:
        if x["path"].startswith(("lib/libutils", "lib64/libutils", "bin/hw/android.hardware.usb", "lib/hw/camera", "lib64/libsec-ril", "lib/android.hardware", "lib64/android.hardware")):
            print("CANDIDATE", x["path"], "same architecture", x["same_architecture"], "new needed", ",".join(x["added_dependencies"]))
    for x in report["donor_only"]:
        if "libutils-v30" in x or "android.hardware.usb" in x:
            print("DONOR ONLY", x)
if __name__=="__main__":
    main()
