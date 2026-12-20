#!/usr/bin/env python3
"""Assemble the first A20s Android 17 AArch64 vendor service overlay."""
import argparse
import hashlib
import json
import os
import pathlib
import shutil
import stat
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE_DIRS = ("app", "bin", "etc", "firmware", "framework", "lib", "lib64", "odm", "overlay", "rfs")
SOURCE_FILES = ("build.prop", "default.prop", "ueventd.rc")
MANIFEST = ROOT / "android17" / "replacements.json"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def safe_relative(value):
    path = pathlib.PurePosixPath(value)
    require(not path.is_absolute() and all(part not in ("", ".", "..") for part in path.parts),
            "Unsafe relative path in replacement manifest: " + value)
    return pathlib.Path(*path.parts)


def verify_arm64_executable(path, label):
    require(path.is_file(), label + " is missing: " + str(path))
    require(path.stat().st_mode & 0o111, label + " is not executable: " + str(path))
    with path.open("rb") as stream:
        header = stream.read(20)
    require(len(header) >= 20 and header[:4] == b"\x7fELF",
            label + " is not an ELF executable: " + str(path))
    require(header[4] == 2, label + " is not ELF64: " + str(path))
    require(header[5] == 1, label + " is not little-endian: " + str(path))
    machine = int.from_bytes(header[18:20], "little")
    require(machine == 183, label + " is not AArch64 (e_machine=" + str(machine) + "): " + str(path))


def verify_init_rc(path, service_name, service_path):
    require(path.is_file(), "Missing init service file: " + str(path))
    lines = [line.strip() for line in path.read_text(errors="replace").splitlines()]
    expected = "service " + service_name + " " + service_path
    require(expected in lines,
            "Init service declaration mismatch in " + str(path) + "; expected: " + expected)


def copy_source_tree(destination):
    destination.mkdir(parents=True, exist_ok=False)
    for name in SOURCE_DIRS:
        source = ROOT / name
        require(source.is_dir(), "Vendor source directory is missing: " + str(source))
        shutil.copytree(source, destination / name, symlinks=True)
    for name in SOURCE_FILES:
        source = ROOT / name
        require(source.is_file(), "Vendor source file is missing: " + str(source))
        shutil.copy2(source, destination / name, follow_symlinks=False)


def apply_service_replacements(stage, product_out, manifest):
    results = []
    for entry in manifest["services"]:
        service_id = entry["id"]
        legacy_binary = stage / safe_relative(entry["legacy_binary"])
        legacy_rc = stage / safe_relative(entry["legacy_rc"])
        target_binary = stage / safe_relative(entry["target_binary"])
        target_rc = stage / safe_relative(entry["target_rc"])
        product_binary = product_out / safe_relative(entry["product_binary"])
        product_rc = product_out / safe_relative(entry["product_rc"])

        require(product_binary.is_file(),
                service_id + " product binary is absent: " + str(product_binary))
        require(product_rc.is_file(),
                service_id + " product init file is absent: " + str(product_rc))
        verify_arm64_executable(product_binary, service_id + " service")
        verify_init_rc(product_rc, entry["service_name"], entry["service_path"])

        product_vintf = None
        target_vintf = None
        if bool(entry.get("product_vintf")) != bool(entry.get("target_vintf")):
            raise RuntimeError(service_id + " must map both PRODUCT_OUT and staged VINTF paths")
        if entry.get("product_vintf"):
            product_vintf = product_out / safe_relative(entry["product_vintf"])
            target_vintf = stage / safe_relative(entry["target_vintf"])
            require(product_vintf.is_file(),
                    service_id + " VINTF fragment is absent: " + str(product_vintf))
            try:
                vintf_root = ET.parse(product_vintf).getroot()
            except ET.ParseError as exc:
                raise RuntimeError(service_id + " VINTF fragment is malformed: " + str(exc)) from exc
            require(vintf_root.tag == "manifest",
                    service_id + " VINTF fragment root is not <manifest>")
            if service_id == "cas":
                cas_hal = next((hal for hal in vintf_root.findall("hal")
                                if hal.findtext("name") == "android.hardware.cas"), None)
                require(cas_hal is not None and "1.2" in
                        [value.text for value in cas_hal.findall("version")],
                        "CAS VINTF fragment must declare android.hardware.cas@1.2")
                require(any(interface.findtext("name") == "IMediaCasService"
                            and any(instance.text == "default"
                                    for instance in interface.findall("instance"))
                            for interface in cas_hal.findall("interface")),
                        "CAS VINTF fragment must declare IMediaCasService/default")

        # Remove the old vendor service before installing the product-built one.
        for old in (legacy_binary, legacy_rc):
            if old.exists() or old.is_symlink():
                if old.is_dir() and not old.is_symlink():
                    raise RuntimeError("Refusing to remove a directory as a legacy service: " + str(old))
                old.unlink()

        target_binary.parent.mkdir(parents=True, exist_ok=True)
        target_rc.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(product_binary, target_binary)
        shutil.copy2(product_rc, target_rc)
        if product_vintf is not None and target_vintf is not None:
            target_vintf.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(product_vintf, target_vintf)
        target_binary.chmod(target_binary.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        verify_arm64_executable(target_binary, service_id + " staged service")
        verify_init_rc(target_rc, entry["service_name"], entry["service_path"])

        results.append({
            "id": service_id,
            "service": entry["service_name"],
            "binary": entry["target_binary"],
            "binary_sha256": sha256(target_binary),
            "binary_bytes": target_binary.stat().st_size,
            "init_rc": entry["target_rc"],
            "init_rc_sha256": sha256(target_rc),
            "vintf_fragment": entry.get("target_vintf"),
            "vintf_sha256": sha256(target_vintf) if target_vintf is not None else None,
            "elf_class": 64,
            "elf_machine": "AArch64"
        })

    # init.qcom.rc intentionally overrides the AOSP audio service declaration.
    audio = next(x for x in manifest["services"] if x["id"] == "audio")
    qcom_path = stage / safe_relative(audio["qcom_override_file"])
    require(qcom_path.is_file(), "Missing Qualcomm init override: " + str(qcom_path))
    qcom_lines = qcom_path.read_text(errors="replace").splitlines()
    marker = "service " + audio["service_name"] + " " + audio["service_path"]
    require(marker in qcom_lines, "The Qualcomm audio override no longer targets the audio service")
    index = qcom_lines.index(marker)
    block = qcom_lines[index:index + 14]
    require(any(line.strip() == "override" for line in block),
            "The Qualcomm audio service must retain its explicit override option")

    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product-out", required=True, type=pathlib.Path,
                        help="Android PRODUCT_OUT directory containing vendor/ output")
    parser.add_argument("--output", required=True, type=pathlib.Path,
                        help="new vendor.img path; it must not already exist")
    parser.add_argument("--verify-mount", action="store_true",
                        help="perform privileged read-only mount verification")
    args = parser.parse_args()

    product_out = args.product_out.resolve()
    require(product_out.is_dir(), "PRODUCT_OUT directory does not exist: " + str(product_out))
    require((product_out / "vendor").is_dir(),
            "PRODUCT_OUT/vendor is missing; build the A20s vendor modules first")
    manifest = json.loads(MANIFEST.read_text())
    require(manifest.get("schema") == 1, "Unsupported service replacement manifest schema")
    require({x.get("id") for x in manifest.get("services", [])} == {"audio", "camera", "cas"},
            "The first migration stage must contain exactly audio, camera and CAS")

    output = args.output.resolve()
    require(not output.exists(), "Output already exists: " + str(output))
    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="a20s-arm64-vendor-", dir=output.parent) as temp:
        stage = pathlib.Path(temp) / "vendor-source"
        copy_source_tree(stage)
        replacements = apply_service_replacements(stage, product_out, manifest)

        command = [
            sys.executable,
            str(ROOT / "tools" / "reconstruct-vendor.py"),
            str(output),
            "--source-tree",
            str(stage)
        ]
        if args.verify_mount:
            command.append("--verify-mount")
        subprocess.run(command, check=True)

        try:
            source_commit = subprocess.check_output(
                ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
            ).strip()
        except (OSError, subprocess.CalledProcessError):
            source_commit = "unknown"

        sidecar = {
            "schema": 1,
            "target": manifest["target"],
            "source_vendor": manifest["source_vendor"],
            "source_commit": source_commit,
            "product_out": str(product_out),
            "replacements": replacements,
            "image_sha256": sha256(output),
            "image_bytes": output.stat().st_size,
            "reconstructed": True,
            "elf64_replacements_verified": True,
            "whole_vendor_arm64_only": False,
            "remaining_blockers": manifest["not_migrated_by_this_stage"],
            "avb_signed": False,
            "boot_tested": False
        }
        sidecar_path = output.with_name(output.name + ".arm64-overlay.json")
        sidecar_path.write_text(json.dumps(sidecar, indent=2) + "\n")
        print("Built staged Android 17 vendor image:", output)
        print("Service replacements:", ", ".join(x["id"] for x in replacements))
        print("Whole-vendor AArch64-only status: NOT COMPLETE")
        print("Overlay report:", sidecar_path)


if __name__ == "__main__":
    main()
