# Galaxy A20s experimental GSI vendor

Clean A207MUBS4CWF1 Android 11 baseline. Six redundant SELinux alias pairs removed for the previously tested system_ext policy; vendor Bluetooth firmware property is an exact string match. Corrected two ueventd syntax errors. VNDK 30, BoringSSL self-tests, stock encryption settings and binary HALs remain intact. This is not a VNDK upgrade. Other GSIs may need the original alias definitions or additional policy adjustments. Invalid system APEX packages cannot be repaired here.

The reconstruct workflow builds a 960 MiB raw ext4 vendor image from the Git dump, preserving known labels and fs_config overrides and inferring other metadata. Read-only mount and e2fsck verification are mandatory before publishing a prerelease. The image is experimental, not stock-metadata-identical, not AVB signed, and not boot tested. Back up vendor before any device testing. Verify partition capacity and decompress vendor.img.gz before use.
