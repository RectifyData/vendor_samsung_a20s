#!/usr/bin/env python3
"""Validate A20s Pronto WLAN runtime power-policy configuration."""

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
    pattern = re.compile(r"^\s*" + re.escape(key) + r"\s*=\s*([^#\s]+)", re.M)
    return pattern.findall(text)


for path in CONFIGS:
    require(path.is_file(), f"required WLAN config is missing: {path.relative_to(ROOT)}")
    text = path.read_text(encoding="utf-8")
    ps = setting_values(text, "isAndroidPsEn")
    require(ps == ["1"], f"{path.relative_to(ROOT)} must contain exactly one isAndroidPsEn=1")
    require(setting_values(text, "gEnableBmps") == ["1"],
            f"{path.relative_to(ROOT)} must retain beacon-mode power saving")
    require(setting_values(text, "gEnableImps") == ["1"],
            f"{path.relative_to(ROOT)} must retain idle-mode power saving")

print("PASS: firmware and vendor Wi-Fi configs hand runtime power-save policy to Android")
print("PASS: BMPS and IMPS remain enabled; no blanket Wi-Fi power-save disable")
