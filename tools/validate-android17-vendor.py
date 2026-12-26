#!/usr/bin/env python3
"""Static Android 17 GSI readiness checks for the legacy SM-A207M vendor.

This is deliberately not a boot certification tool. It checks invariants that
can be proved from the checked-in vendor payload and emits explicit runtime
items that still require the matching Android 17 system image and device.
"""
import argparse
import json
import pathlib
import re
import struct
import sys
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]
EXPECTED_KERNEL_VERMAGIC = (
    b"vermagic=4.9.227-perf-22853213 SMP preempt mod_unload "
    b"modversions aarch64"
)

errors = []
warnings = []
checks = []


def require(condition, message):
    if condition:
        checks.append(message)
    else:
        errors.append(message)


def warn(message):
    warnings.append(message)


def read(path, binary=False):
    p = ROOT / path
    if not p.is_file():
        raise FileNotFoundError(path)
    return p.read_bytes() if binary else p.read_text(errors="replace")


def properties(text):
    result = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        result[key.strip()] = value.strip()
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", nargs="?", type=pathlib.Path)
    parser.add_argument("--audit-report", type=pathlib.Path)
    args = parser.parse_args()

    build = properties(read("build.prop"))
    sdk = build.get("ro.vendor.build.version.sdk")
    first_api = build.get("ro.product.first_api_level")
    sepolicy = read("etc/selinux/plat_sepolicy_vers.txt").strip()

    abi_list = build.get("ro.vendor.product.cpu.abilist")
    abi32 = build.get("ro.vendor.product.cpu.abilist32", "")
    abi64 = build.get("ro.vendor.product.cpu.abilist64")
    require(abi_list == "arm64-v8a,armeabi-v7a,armeabi"
            and abi32 == "armeabi-v7a,armeabi" and abi64 == "arm64-v8a",
            "vendor advertises both ABI widths required by preserved AArch64 and ARM32 vendor components")
    boringssl_rc = read("etc/init/boringssl_self_test.rc")
    boringssl64 = read("bin/boringssl_self_test64", binary=True)
    require("boringssl_self_test32" not in boringssl_rc
            and not (ROOT / "bin/boringssl_self_test32").exists(),
            "32-bit BoringSSL test and init service are absent")
    require(boringssl64[:4] == b"\x7fELF" and boringssl64[4] == 2
            and boringssl64[5] == 1
            and struct.unpack_from("<H", boringssl64, 18)[0] == 183,
            "BoringSSL self-test is a 64-bit little-endian AArch64 ELF")
    matrix = ET.parse(ROOT / "etc/vintf/compatibility_matrix.xml").getroot()
    vendor_ndk = matrix.findtext("./vendor-ndk/version")
    manifest = ET.parse(ROOT / "etc/vintf/manifest.xml").getroot()
    target_level = manifest.get("target-level")

    require(first_api == "28",
            "vendor baseline retains the SM-A207M Android 9 launch API level (28)")
    require(sdk == "30" and sepolicy == "30.0" and vendor_ndk == "30",
            "Android 11 vendor SDK, SELinux policy version and VNDK baseline remain aligned")
    require(target_level == "3",
            "VINTF target FCM level remains the device's original level 3 (not arbitrarily raised)")

    # Parse all VINTF fragments. A malformed fragment can prevent device
    # manifest assembly even if the top-level manifest itself parses.
    vintf_xml = sorted((ROOT / "etc/vintf").rglob("*.xml"))
    parse_failures = []
    for path in vintf_xml:
        try:
            ET.parse(path)
        except (ET.ParseError, OSError) as exc:
            parse_failures.append(f"{path.relative_to(ROOT)}: {exc}")
    require(not parse_failures,
            "all VINTF manifest and matrix XML files parse"
            + (": " + "; ".join(parse_failures) if parse_failures else ""))

    # The loader must use the in-vendor AArch64 modprobe and the matching
    # 4.9.227 Pronto module; do not force-load a module built for another ABI.
    modprobe = read("bin/modprobe", binary=True)
    require(len(modprobe) >= 20 and modprobe[:4] == b"\x7fELF"
            and modprobe[4] == 2 and modprobe[5] == 1
            and struct.unpack_from("<H", modprobe, 18)[0] == 183,
            "vendor/bin/modprobe is a 64-bit little-endian AArch64 ELF executable")

    wifi_rc = read("etc/init/wifi_netfix.rc")
    load_line = (
        "exec_background u:r:vendor_modprobe:s0 -- "
        "/vendor/bin/modprobe -a -d /vendor/lib/modules pronto_wlan"
    )
    require("on early-boot\n" in wifi_rc and load_line in wifi_rc,
            "Pronto WLAN module insertion runs asynchronously during early-boot")
    require(not re.search(r"(?m)^\s*exec\s+u:r:vendor_modprobe:s0", wifi_rc),
            "Pronto module insertion must not block init's command queue")
    require(wifi_rc.index(load_line) < wifi_rc.index("service wcnss-service"),
            "Pronto module load action precedes the WCNSS service definition")
    for node in ("/sys/module/wlan", "/dev/wcnss_wlan", "/dev/wcnss_ctrl"):
        wait_line = f"wait {node} 5"
        require(wait_line in wifi_rc and wifi_rc.index(wait_line) > wifi_rc.index(load_line)
                and wifi_rc.index(wait_line) < wifi_rc.index("service wcnss-service"),
                "Wi-Fi startup waits for " + node + " after module insertion")

    # WLAN calibration/NV files are packaged in /vendor/firmware, not only in
    # the separate APNHLOS firmware mount. ueventd must search both locations.
    ueventd = read("ueventd.rc")
    firmware_search = re.findall(r"(?m)^firmware_directories\s+(.+?)\s*$", ueventd)
    require(len(firmware_search) == 1
            and "/vendor/firmware/" in firmware_search[0].split(),
            "ueventd searches the packaged /vendor/firmware directory")
    require(re.search(r"(?m)^/sys/class/leds/lcd-backlight\s+brightness\s+0664\s+system\s+system$", ueventd),
            "ueventd grants the Android lights HAL write access to LCD brightness")
    for node in ("/dev/wcnss_wlan", "/dev/wcnss_ctrl"):
        require(re.search(rf"(?m)^{re.escape(node)}\s+0660\s+system\s+system$", ueventd),
                node + " is available to the WCNSS system service")
    for path in (
        "firmware/wlan/prima/WCNSS_cfg.dat",
        "firmware/wlan/prima/WCNSS_qcom_cfg.ini",
        "firmware/wlan/prima/WCNSS_qcom_wlan_nv.bin",
        "firmware/wlan/prima/WCNSS_wlan_dictionary.dat",
    ):
        require((ROOT / path).is_file(), f"{path} is present")

    wlan_alias = ROOT / "lib/modules/wlan.ko"
    require(wlan_alias.is_symlink()
            and wlan_alias.readlink().as_posix() == "/vendor/lib/modules/pronto_wlan.ko",
            "legacy wlan.ko alias resolves to the single packaged Pronto module")

    modules = read("lib/modules/pronto_wlan.ko", binary=True)
    require(EXPECTED_KERNEL_VERMAGIC in modules,
            "Pronto WLAN module vermagic matches the A20s 4.9.227 kernel")
    require("pronto_wlan.ko" in read("lib/modules/modules.load")
            and "/vendor/lib/modules/pronto_wlan.ko:" in read("lib/modules/modules.dep"),
            "Pronto module is present in load order and dependency metadata")

    for path in ("bin/wcnss_service", "bin/cnss-daemon"):
        require((ROOT / path).is_file(), f"{path} exists for Wi-Fi startup")
    require("service wcnss-service /vendor/bin/wcnss_service" in wifi_rc
            and "service cnss-daemon /vendor/bin/cnss-daemon -n -l" in wifi_rc
            and wifi_rc.count("    override") == 2,
            "WCNSS and CNSS services use existing vendor binaries and explicit overrides")
    wifi_hal_rc = read("etc/init/android.hardware.wifi@1.0-service.rc")
    require((ROOT / "bin/hw/android.hardware.wifi@1.0-service").is_file()
            and "interface android.hardware.wifi@1.0::IWifi default" in wifi_hal_rc
            and "interface android.hardware.wifi@1.4::IWifi default" in wifi_hal_rc,
            "legacy Wi-Fi HAL executable and HIDL service interfaces are present")
    file_contexts_for_wifi = read("etc/selinux/vendor_file_contexts")
    require(all(node + " " in file_contexts_for_wifi and "u:object_r:wcnss_device:s0" in file_contexts_for_wifi
                for node in ("/dev/wcnss_wlan", "/dev/wcnss_ctrl")),
            "WCNSS character devices retain their dedicated SELinux label")

    cil = read("etc/selinux/vendor_sepolicy.cil")
    required_policy = (
        "(type vendor_modprobe)",
        "(allow vendor_modprobe self (capability (sys_module)))",
        "(allow vendor_modprobe vendor_file_30_0 (system (module_load)))",
        "(allow vendor_modprobe vendor_toolbox_exec_30_0 (file (read getattr map execute open entrypoint)))",
    )
    require(all(rule in cil for rule in required_policy),
            "vendor_modprobe domain has its expected execution and module-loading permissions")

    file_contexts = read("etc/selinux/vendor_file_contexts")
    require("/(vendor|system/vendor)/bin/cnss-daemon"
            in file_contexts and "/(vendor|system/vendor)/bin/wcnss_service" in file_contexts,
            "CNSS and WCNSS executables retain their vendor service SELinux labels")

    # Two legacy factory properties intentionally retain their stock system_prop
    # labels in the Android 11 proprietary policy. Report them for Android 17
    # compatibility review; do not silently relabel them without migrating all
    # platform/vendor readers and writers together.
    property_contexts = read("etc/selinux/vendor_property_contexts")
    legacy_factory_props = [
        line.strip() for line in property_contexts.splitlines()
        if re.match(r"persist\.factory\.mmi\.(mode|running)\s+", line)
        and "u:object_r:system_prop:s0" in line
    ]
    if legacy_factory_props:
        warn("legacy factory MMI properties retain stock system_prop labels; "
             "migrate only with verified platform/vendor reader-writer changes: "
             + "; ".join(legacy_factory_props))

    if args.audit_report:
        audit = json.loads(args.audit_report.read_text())
        module_entries = audit.get("module_vermagic", [])
        pronto_seen = any(
            "pronto_wlan.ko" in entry.get("modules", [])
            and entry.get("vermagic") != "(missing vermagic)"
            for entry in module_entries
        )
        require(pronto_seen,
                "static vendor audit extracts Pronto vermagic from the module binary")
        require(not audit.get("xml_parse_errors"),
                "static vendor audit reports no XML parse errors")
    else:
        warn("pass --audit-report to cross-check the complete module inventory report")

    result = {
        "scope": "static vendor payload checks only",
        "device": build.get("ro.product.vendor.model", "unknown"),
        "vendor_fingerprint": build.get("ro.vendor.build.fingerprint", "unknown"),
        "android_vendor_release": build.get("ro.vendor.build.version.release", "unknown"),
        "vendor_sdk": sdk,
        "first_api_level": first_api,
        "vendor_ndk": vendor_ndk,
        "sepolicy_version": sepolicy,
        "vintf_target_level": target_level,
        "boot_tested": False,
        "status": "PASS_STATIC_CHECKS" if not errors else "FAIL",
        "checks_passed": checks,
        "warnings": warnings,
        "errors": errors,
        "runtime_validation_required": [
            "Build Android 17 with TARGET_ARCH=arm64, TARGET_SUPPORTS_64_BIT_APPS=true and TARGET_SUPPORTS_32_BIT_APPS=true so /system/bin/linker and the matching /system/lib ARM32 bionic runtime exist for preserved 32-bit vendor services.",
            "Verify /system/bin/linker, the 32-bit system library set and vendor linker namespaces on the final GSI; vendor ABI properties alone do not provide the 32-bit runtime.",
            "Boot the exact Android 17 GSI with the matching boot image and kernel on SM-A207M.",
            "Verify SELinux stays enforcing and inspect AVC denials, especially vendor property access and executable labels.",
            "Verify VINTF framework/device compatibility and that each declared HAL actually registers.",
            "Verify WLAN module insertion, WCNSS firmware handshake, wlan0 creation, supplicant startup and scanning.",
            "Validate display wake/brightness, audio, camera, sensors, NFC, Bluetooth, radio and encryption on-device.",
            "Validate Android 17 framework requirements against the 4.9.227 kernel; vendor-only changes cannot add missing kernel features.",
        ],
        "not_claimed": [
            "This report is not proof that Android 17 boots.",
            "No VNDK, vendor SDK, SELinux policy version or VINTF FCM level is fabricated or upgraded.",
            "No proprietary HAL or firmware was replaced.",
        ],
    }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({
        "status": result["status"],
        "checks_passed": len(checks),
        "warnings": len(warnings),
        "errors": errors,
    }, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
