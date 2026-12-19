#!/usr/bin/env python3
"""Report ELF bitness and active init-service ABI in the vendor payload.

This is diagnostic: 32-bit payload is recorded rather than silently deleted.
The 64-bit-only reconstruction must review every reported 32-bit service
before removing its executable or dependent libraries.
"""
import json
import os
import pathlib
import shlex
import struct
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCAN_ROOTS = ("app", "bin", "framework", "lib", "lib64", "odm")


def elf_info(path):
    try:
        with path.open("rb") as stream:
            header = stream.read(20)
    except (OSError, RuntimeError):
        return None
    if len(header) < 20 or header[:4] != b"\x7fELF":
        return None
    elf_class = header[4]
    data = header[5]
    if data not in (1, 2) or elf_class not in (1, 2):
        return {"class": elf_class, "machine": None, "arch": "invalid-header"}
    order = "<" if data == 1 else ">"
    machine = struct.unpack(order + "H", header[18:20])[0]
    arch = {40: "ARM", 183: "AArch64"}.get(machine, f"EM_{machine}")
    return {
        "class": 32 if elf_class == 1 else 64,
        "machine": machine,
        "arch": arch,
    }


def readelf_details(path):
    """Return the ELF interpreter and DT_NEEDED names when binutils is available."""
    try:
        program = subprocess.run(
            ["readelf", "-l", str(path)], capture_output=True, text=True, check=False
        ).stdout
        dynamic = subprocess.run(
            ["readelf", "-d", str(path)], capture_output=True, text=True, check=False
        ).stdout
    except OSError:
        return {"interpreter": None, "needed": [], "readelf_available": False}
    import re
    match = re.search(r"Requesting program interpreter:\s*([^\]]+)", program)
    needed = re.findall(r"Shared library: \[([^\]]+)\]", dynamic)
    return {
        "interpreter": match.group(1).strip() if match else None,
        "needed": sorted(set(needed)),
        "readelf_available": True,
    }


def vendor_path(path):
    if path.startswith("/system/vendor/"):
        path = path[len("/system"):]
    if path.startswith("/vendor/"):
        return ROOT / path[len("/vendor/"):]
    if path.startswith("/odm/"):
        return ROOT / "odm" / path[len("/odm/"):]
    return None


elf32 = []
elf64 = []
other_elf = []
for root_name in SCAN_ROOTS:
    root = ROOT / root_name
    if not root.exists():
        continue
    for current, dirs, files in os.walk(root, followlinks=False):
        dirs.sort()
        files.sort()
        for name in files:
            path = pathlib.Path(current) / name
            info = elf_info(path)
            if not info:
                continue
            record = {"path": str(path.relative_to(ROOT)), **info}
            if info["class"] == 32:
                elf32.append(record)
            elif info["class"] == 64 and info["machine"] == 183:
                elf64.append(record)
            else:
                other_elf.append(record)

service_elf32 = []
missing_services = []
rc_files = []
for root_name in ("app", "bin", "etc", "framework", "lib", "lib64", "odm"):
    root = ROOT / root_name
    if root.exists():
        rc_files.extend(p for p in root.rglob("*.rc") if p.is_file())

for rc in sorted(set(rc_files)):
    try:
        lines = rc.read_text(errors="replace").splitlines()
    except OSError:
        continue
    for line_number, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            tokens = shlex.split(stripped, comments=True)
        except ValueError:
            continue
        if len(tokens) < 3 or tokens[0] != "service":
            continue
        path = vendor_path(tokens[2])
        if path is None or "$" in tokens[2]:
            continue
        info = elf_info(path)
        if info is None:
            if not path.exists():
                missing_services.append({
                    "rc": str(rc.relative_to(ROOT)),
                    "line": line_number,
                    "service": tokens[1],
                    "path": tokens[2],
                })
            continue
        if info["class"] == 32:
            service_elf32.append({
                "rc": str(rc.relative_to(ROOT)),
                "line": line_number,
                "service": tokens[1],
                "path": tokens[2],
                **info,
            })

lib64_names = {
    path.name for path in (ROOT / "lib64").rglob("*")
    if path.is_file() or path.is_symlink()
}
for service in service_elf32:
    details = readelf_details(vendor_path(service["path"]))
    service.update(details)
    service["needed_present_in_vendor_lib64"] = [
        name for name in details["needed"] if name in lib64_names
    ]
    service["needed_missing_from_vendor_lib64"] = [
        name for name in details["needed"] if name not in lib64_names
    ]

elf32_libs_without_64bit_basename = [
    item for item in elf32
    if item["path"].startswith("lib/") and pathlib.Path(item["path"]).name not in lib64_names
]

report = {
    "scope": "static vendor ELF bitness and init-service audit",
    "boot_tested": False,
    "counts": {
        "elf32": len(elf32),
        "elf64_aarch64": len(elf64),
        "other_elf": len(other_elf),
        "init_rc_files": len(set(rc_files)),
        "init_services_with_elf32_executable": len(service_elf32),
        "elf32_libs_without_same_basename_in_lib64": len(elf32_libs_without_64bit_basename),
        "missing_absolute_vendor_service_executables": len(missing_services),
    },
    "elf32_files": elf32,
    "elf32_libs_without_same_basename_in_lib64": elf32_libs_without_64bit_basename,
    "other_elf": other_elf,
    "init_services_with_elf32_executable": service_elf32,
    "missing_absolute_vendor_service_executables": missing_services,
}
if len(sys.argv) > 1:
    output = pathlib.Path(sys.argv[1])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report["counts"], indent=2))
if service_elf32:
    print("32-bit init service executables:")
    for item in service_elf32:
        print(f"  {item['rc']}:{item['line']} {item['service']} -> {item['path']}")
if missing_services:
    print("Missing absolute vendor service executables:")
    for item in missing_services:
        print(f"  {item['rc']}:{item['line']} {item['service']} -> {item['path']}")
