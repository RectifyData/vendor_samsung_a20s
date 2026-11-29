# SM-A207M experimental GSI vendor

Stock base: c708f666ab857d8c6ba1f1673715defa3a5fb3e8 (A207MUBS4CWF1, Android 11, 2023-05-01 security patch). Target Android 15–17 GSIs; none is boot-verified.

The fstab change does not decrypt existing userdata and modern GSIs may not support legacy footer encryption. VaultKeeper init and VINTF fragment are removed; no other security HALs were removed. Use only on your own unlocked test device. No AVB signing or flashing is performed. Keep stock backups and do not assume this image boots.

Nonsecure VP9 and its performance entries removed; secure decoder retained. Primary output no longer has DEEP_BUFFER; Samsung compressed offload removed. Zram skips initialized devices; 2 GB retains 1536 MiB, 3 GB gets 2048 MiB. No new LMK or logging properties: PSI depends on kernel and GSI lmkd; the vendor logging property's consumer is unverified. Sensors, vendor security patch, Wi-Fi, Bluetooth audio and GNSS declarations remain unchanged. No battery percentage fix is asserted.

Overlays pinned to phhusson/vendor_hardware_overlay@51a175d0f5ad6dbb9817b43c752e001563b27bb9; upstream public platform signing key is not Samsung's key. Manifest wildcard condition +*samsung/a20s* requires compatible GSI property matching; stock or other GSIs may ignore it. APK signature verification does not establish overlay activation or resource compatibility.

## Packing
Open [Pack-A20s-Vendor.ipynb](tools/Pack-A20s-Vendor.ipynb) in Colab or use Linux with root, loop mount support, Python 3.11+, aapt, apksigner, e2fsprogs and util-linux. Build overlays if absent: bash tools/build-overlays.sh. Then sudo bash tools/pack-vendor.sh /path/to/stock/vendor.img /path/to/new/vendor.img --expected-sha256 ORIGINAL_HASH (optional hash from your independent backup record). Requires exact 1,006,632,960-byte raw ext4 input. Every touched stock file is checked against its Git blob before modification; original and output SHA-256 and file hashes are recorded. Existing files are edited in place with metadata checks; new overlays inherit a verified existing overlay file's metadata. No sparse conversion, resizing or filesystem rebuild. If the kernel refuses SELinux xattr preservation or Colab denies loop mounts, stop. Validate boot separately on hardware.
