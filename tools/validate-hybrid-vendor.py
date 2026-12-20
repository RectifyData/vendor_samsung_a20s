#!/usr/bin/env python3
"""Validate the A20s hybrid-ABI vendor and its architecture-aware links.

This intentionally does not require zero ELF32: hardware-critical A207M
camera, DRM/key provisioning, OMX and SSG/QMI components remain ARM32 until
verified replacements exist. The matching Android system image must supply
the 32-bit linker/runtime.
"""
import argparse
import json
import os
import pathlib
import posixpath
import struct
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
POLICY_PATH = ROOT / "android17" / "hybrid-abi-policy.json"
errors = []
checks = []


def require(condition, message):
    if condition:
        checks.append(message)
    else:
        errors.append(message)


def elf(path):
    data = path.read_bytes()
    if len(data) < 20 or data[:4] != b"\x7fELF":
        return None
    return data[4], struct.unpack_from("<H", data, 18)[0]


def read(path):
    return (ROOT / path).read_text(errors="replace")


def verify_preserved_service(item):
    binary = ROOT / item["binary"]
    init = ROOT / item["init"]
    require(binary.is_file(), f'{item["id"]}: preserved binary exists at {item["binary"]}')
    require(init.is_file(), f'{item["id"]}: init file exists at {item["init"]}')
    if binary.is_file():
        info = elf(binary)
        require(info == (1, 40),
                f'{item["id"]}: retained executable is ELF32 ARM (not renamed or relabelled)')
    if init.is_file():
        require(item["declaration"] in init.read_text(errors="replace").splitlines(),
                f'{item["id"]}: init still points to the original preserved executable')


def mapped_symlink_target(link_path, raw_target, external_prefixes):
    """Resolve a link inside the vendor namespace without following host paths."""
    if raw_target.startswith("/"):
        if any(raw_target == p or raw_target.startswith(p.rstrip("/") + "/")
               for p in external_prefixes):
            return None, True
        for prefix in ("/vendor/", "/system/vendor/"):
            if raw_target.startswith(prefix):
                suffix = raw_target[len(prefix):]
                return pathlib.PurePosixPath(posixpath.normpath(suffix)), False
        # /system is provided by the Android system image, not this vendor tree.
        if raw_target == "/system" or raw_target.startswith("/system/"):
            return None, True
        return None, True

    base = str(link_path.parent.relative_to(ROOT))
    combined = posixpath.normpath(posixpath.join(base, raw_target))
    if combined == ".." or combined.startswith("../") or combined.startswith("/"):
        return None, False
    return pathlib.PurePosixPath(combined), False


def validate_symlinks(policy):
    external = policy["link_policy"]["preserve_runtime_mount_symlinks"]
    seen = 0
    internal = 0
    for current, dirs, files in os.walk(ROOT, followlinks=False):
        dirs.sort()
        files.sort()
        for name in dirs + files:
            path = pathlib.Path(current) / name
            if not path.is_symlink():
                continue
            seen += 1
            raw = os.readlink(path)
            target_rel, runtime_external = mapped_symlink_target(path, raw, external)
            if runtime_external:
                continue
            if target_rel is None:
                errors.append(f"unsafe vendor symlink target: {path.relative_to(ROOT)} -> {raw}")
                continue
            target = ROOT / str(target_rel)
            require(target.exists() or target.is_symlink(),
                    f"vendor symlink resolves inside image: {path.relative_to(ROOT)} -> {raw}")
            if not (target.exists() or target.is_symlink()):
                continue
            internal += 1

            source_parts = path.relative_to(ROOT).parts
            target_parts = target_rel.parts
            if source_parts and target_parts:
                if source_parts[0] == "lib" and target_parts[0] == "lib64":
                    errors.append(f"cross-ABI link from lib to lib64: {path.relative_to(ROOT)} -> {raw}")
                if source_parts[0] == "lib64" and target_parts[0] == "lib":
                    errors.append(f"cross-ABI link from lib64 to lib: {path.relative_to(ROOT)} -> {raw}")
    require(seen >= 200, f"vendor symlink inventory is present ({seen} links)")
    require(internal > 0, f"internal vendor symlinks resolve ({internal} links)")
    return {"total_symlinks": seen, "internal_resolved": internal}


def validate_library_arch(directory, expected):
    root = ROOT / directory
    total = 0
    mismatches = []
    aarch64_firmware_in_lib = {
        "libpn547_fw.so", "libpn548ad_fw.so", "libpn551_fw.so",
        "libpn553_fw.so", "libpn557_fw.so", "libsn100u_fw.so"
    }
    for path in root.rglob("*.so"):
        if path.is_symlink() or not path.is_file():
            continue
        relative = path.relative_to(root)
        if directory == "lib" and "modules" in relative.parts:
            continue
        # Qualcomm RFSA ADSP skel/remoteproc payloads live under /vendor/lib
        # for firmware RPC compatibility, but are not Bionic shared libraries
        # loaded by a 32-bit process. Keep them out of the linker ABI test.
        if directory == "lib" and relative.parts[:2] == ("rfsa", "adsp"):
            continue
        info = elf(path)
        if info is None:
            continue
        total += 1
        # These NFC firmware payloads are deliberately packaged under lib/
        # by the original A20M vendor layout; they are not linker libraries.
        if directory == "lib" and path.name in aarch64_firmware_in_lib and info == (2, 183):
            continue
        if info != expected:
            mismatches.append(str(path.relative_to(ROOT)))
    require(not mismatches,
            f"{directory}/ shared objects keep the expected ABI ({total} ELF files)"
            + (": " + ", ".join(mismatches[:12]) if mismatches else ""))
    return {"elf_shared_objects": total, "mismatches": mismatches}


def count_embedded_elf32(path):
    count = 0
    with zipfile.ZipFile(path) as archive:
        for item in archive.infolist():
            if not item.filename.endswith(".so"):
                continue
            with archive.open(item) as stream:
                header = stream.read(20)
            if len(header) >= 20 and header[:4] == b"\x7fELF" and header[4] == 1:
                count += 1
    return count


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=pathlib.Path)
    args = parser.parse_args()

    policy = json.loads(POLICY_PATH.read_text())
    props = {}
    for line in read("build.prop").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            props[key.strip()] = value.strip()

    require(policy.get("mode") == "hybrid-arm64-arm32-vendor",
            "migration policy explicitly selects hybrid ABI")
    require(props.get("ro.vendor.product.cpu.abilist") == "arm64-v8a,armeabi-v7a,armeabi"
            and props.get("ro.vendor.product.cpu.abilist32") == "armeabi-v7a,armeabi"
            and props.get("ro.vendor.product.cpu.abilist64") == "arm64-v8a",
            "vendor ABI properties truthfully advertise both retained architectures")

    for item in policy["preserve_arm32_services"]:
        verify_preserved_service(item)

    for item in policy.get("already_aarch64_services", []):
        binary = ROOT / item["binary"]
        init = ROOT / item["init"]
        require(binary.is_file(), f'{item["id"]}: existing AArch64 binary is present')
        require(init.is_file(), f'{item["id"]}: matching init file is present')
        if binary.is_file():
            require(elf(binary) == (2, 183),
                    f'{item["id"]}: existing A207M service remains ELF64 AArch64')
        if init.is_file():
            require(item["declaration"] in init.read_text(errors="replace").splitlines(),
                    f'{item["id"]}: init still points to the A207M-matched service')

    for item in policy["replace_with_aarch64_product_build"]:
        # These are replaced only by PRODUCT_OUT binaries at image-assembly
        # time. The tracked baseline intentionally remains untouched.
        require((ROOT / item["binary"]).is_file(),
                f'{item["id"]}: original service remains available in the tracked baseline')

    embedded = {}
    for item in policy["preserve_embedded_arm32"]:
        path = ROOT / item["apk"]
        require(path.is_file(), f'preserved APK exists: {item["apk"]}')
        actual = count_embedded_elf32(path) if path.is_file() else 0
        embedded[item["apk"]] = actual
        require(actual == item["count"],
                f'preserved APK contains {item["count"]} ARM32 native libraries (found {actual})')

    lib32 = validate_library_arch("lib", (1, 40))
    lib64 = validate_library_arch("lib64", (2, 183))
    links = validate_symlinks(policy)

    boringssl = elf(ROOT / "bin/boringssl_self_test64")
    require(boringssl == (2, 183), "BoringSSL vendor self-test remains AArch64")
    require("reboot" not in read("etc/init/boringssl_self_test.rc").lower(),
            "BoringSSL self-test does not trigger a reboot")

    board_fragment = ROOT / "android17/a20s-android17-boardconfig.mk"
    require(board_fragment.is_file(), "Android 17 BoardConfig compatibility fragment exists")
    if board_fragment.is_file():
        board = board_fragment.read_text()
        require("TARGET_SUPPORTS_64_BIT_APPS := true" in board
                and "TARGET_SUPPORTS_32_BIT_APPS := true" in board,
                "Android 17 build enables the two runtime ABIs required by this hybrid vendor")

    result = {
        "scope": "static hybrid-ABI vendor and symlink validation",
        "device": "SM-A207M",
        "mode": policy["mode"],
        "boot_tested": False,
        "checks_passed": checks,
        "errors": errors,
        "preserved_arm32_services": [item["id"] for item in policy["preserve_arm32_services"]],
        "embedded_arm32": embedded,
        "library_architecture": {"lib": lib32, "lib64": lib64},
        "symlinks": links,
        "system_runtime_required": policy["system_runtime"],
        "status": "PASS_STATIC_HYBRID_CHECKS" if not errors else "FAIL"
    }
    rendered = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered)
    print(rendered, end="")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
