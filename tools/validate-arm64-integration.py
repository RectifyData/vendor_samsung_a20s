#!/usr/bin/env python3
"""Static checks for the Android 17 A20s AArch64 service integration kit."""
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    make = (ROOT / "android17/a20s-android17.mk").read_text()
    require("SOONG_CONFIG_android_hardware_audio_run_64bit := true" in make,
            "Audio HAL must be explicitly built as 64-bit")
    for module in (
        "android.hardware.audio.service",
        "android.hardware.camera.provider@2.4-service_64",
        "android.hardware.cas@1.2-service_64",
    ):
        require(module in make, "Missing product module: " + module)

    patch = (ROOT / "android17/patches/hardware_interfaces_cas_arm64.patch").read_text()
    for token in (
        "android.hardware.cas@1.2-service_64",
        'compile_multilib: "64"',
        "android.hardware.cas@1.2-service_64.rc",
        "/vendor/bin/hw/android.hardware.cas@1.2-service_64",
    ):
        require(token in patch, "CAS 64-bit patch is incomplete: " + token)

    manifest = json.loads((ROOT / "android17/replacements.json").read_text())
    require(manifest.get("schema") == 1, "Invalid replacement manifest schema")
    services = manifest.get("services", [])
    require({item["id"] for item in services} == {"audio", "camera", "cas"},
            "Replacement manifest must describe audio, camera and CAS")
    for item in services:
        for key in (
            "legacy_binary", "legacy_rc", "target_binary", "target_rc",
            "product_binary", "product_rc", "service_name", "service_path",
        ):
            require(item.get(key), item["id"] + " lacks " + key)
        expected_rc = "service " + item["service_name"] + " /vendor/" + item["legacy_binary"]
        legacy_rc = (ROOT / item["legacy_rc"]).read_text(errors="replace").splitlines()
        require(expected_rc in [line.strip() for line in legacy_rc],
                item["id"] + " legacy init service does not match its recorded vendor executable")
        expected_target = "/vendor/" + item["target_binary"]
        require(item["service_path"] == expected_target,
                item["id"] + " new init executable does not match its staged vendor path")
        require(item["product_binary"].startswith("vendor/"),
                item["id"] + " product output must be taken from PRODUCT_OUT/vendor")
        if item["id"] == "cas":
            require(item.get("product_vintf") ==
                    "vendor/etc/vintf/manifest/android.hardware.cas@1.2-service.xml",
                    "CAS PRODUCT_OUT VINTF fragment mapping is missing")
            require(item.get("target_vintf") ==
                    "etc/vintf/manifest/android.hardware.cas@1.2-service.xml",
                    "CAS staged vendor VINTF fragment mapping is missing")

    reconstruct = (ROOT / "tools/reconstruct-vendor.py").read_text()
    require("--source-tree" in reconstruct and "source_root/d" in reconstruct,
            "Vendor reconstructor must accept a staged source tree")

    builder = (ROOT / "tools/build-android17-vendor.py").read_text()
    for token in ("verify_arm64_executable", "machine == 183",
                  "reconstruct-vendor.py", "whole_vendor_arm64_only"):
        require(token in builder, "Vendor assembler is missing safety check: " + token)

    documentation = (ROOT / "android17/README.md").read_text()
    for unresolved in ("Widevine DRM", "OMX/Codec2", "SSG/QMI", "1,346 ARM32"):
        require(unresolved in documentation,
                "Documentation must preserve the unresolved blocker: " + unresolved)

    print("Android 17 A20s service integration files validated.")


if __name__ == "__main__":
    main()
