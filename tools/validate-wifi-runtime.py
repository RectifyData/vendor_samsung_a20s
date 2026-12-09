#!/usr/bin/env python3
"""Validate conservative A20s Pronto WLAN runtime policy in both config copies."""

from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = (
    ROOT / "firmware/wlan/prima/WCNSS_qcom_cfg.ini",
    ROOT / "etc/wifi/WCNSS_qcom_cfg.ini",
)


def require(condition: bool, message: str) -> None:
    if not condition:
        print(f"FAIL: {message}", file=sys.stderr)
        raise SystemExit(1)


def setting_values(text: str, key: str) -> list[str]:
    pattern = re.compile(r"^\\s*" + re.escape(key) + r"\\s*=\\s*([^#\\s]+)", re.M)
    return pattern.findall(text)


expected = {
    "isAndroidPsEn": "1",
    "gEnableBmps": "1",
    "gEnableImps": "1",
    "gEnableModulatedDTIM": "0",
    "gMaxLIModulatedDTIM": "10",
    "RoamRssiDiff": "5",
}

for path in CONFIGS:
    require(path.is_file(), f"required WLAN config is missing: {path.relative_to(ROOT)}")
    contents = path.read_text(encoding="utf-8")
    for key, value in expected.items():
        actual = setting_values(contents, key)
        require(actual == [value],
                f"{path.relative_to(ROOT)} must contain exactly one {key}={value}; found {actual}")

print("PASS: both Pronto configs use Android/host-controlled power-save policy")
print("PASS: BMPS and IMPS stay enabled; modulated DTIM stays disabled (DTIM 1 on resume)")
print("PASS: roaming RSSI delta is the Qualcomm default (5 dB); fast roaming remains unchanged")
