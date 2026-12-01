# Galaxy A20s experimental GSI vendor

Clean A207MUBS4CWF1 Android 11 baseline. Six redundant SELinux alias pairs removed for the previously tested system_ext policy; vendor Bluetooth firmware property is an exact string match. Corrected two ueventd syntax errors. VNDK 30, BoringSSL self-tests, stock partition layout and binary HALs remain intact. This is not a VNDK upgrade. Other GSIs may need the original alias definitions or additional policy adjustments. Invalid system APEX packages cannot be repaired here.

The reconstruct workflow builds a 960 MiB raw ext4 vendor image from the Git dump, preserving known labels and fs_config overrides and inferring other metadata. Read-only mount and e2fsck verification are mandatory before publishing a prerelease. The image is experimental, not stock-metadata-identical, not AVB signed, and not boot tested. Back up vendor before any device testing. Verify partition capacity and decompress vendor.img.gz before use.

## Unencrypted bring-up preview

Removes only `fileencryption=ice` from the vendor userdata fstab entry for experimental GSI testing, in response to `enablefilecrypto_failed` (K00R). This does not decrypt previously encrypted data. Back up data before testing; a clean unencrypted userdata filesystem may be necessary. Do not use this build for sensitive data. No automatic formatting or changes to EFS, keys, or crypto self-tests. Other system or boot fstab/init rules may still enforce encryption. Firmware mountpoint directories are restored during reconstruction.

## Consolidated vendor audit

Test3 and Test4: remove four legacy mkdir commands targeting GSI root symlinks/read-only directories, omit absent optional WiGig module, preserve the entire audio module load and verify every listed audio module and dependency. Reconstruct all vendor fstab mountpoints and the optional sysconfig directory. The release includes `vendor-audit.json`, covering init services/imports, XML, module aliases, unresolved symlinks and encryption commands across the dump. Findings are diagnostic, not proof of hardware failure; optional imports and external symlinks are not automatically removed. The long Test4 stall, missing system-side metadata mount, kernel cgroup/binderfs features, system-side init encryption requests and target-specific SELinux are unresolved runtime dependencies. No partition layout, firmware, keys, EFS, or kernel changes.
