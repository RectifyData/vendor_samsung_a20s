# VNDK floor for Android 17 bring-up

Target vendor baseline: VNDK 32 (Android 12L) or newer. The existing A207M reconstructed vendor is VNDK 30, not the final target. Its working ext4 build is a rollback and bring-up baseline.

Preferred donor: https://github.com/ifoodplayer/android_device_samsung_a02q/releases/tag/v1.1.0 (maintainer reports VNDK 32, uses A025FXXS4BVC2 and A207FXXS4CVL1 stock bases). Release vendor.img SHA-256: b0711d43944b2c5574fbd86e31e61eb214b7e66716475ab984685b93ab654ada.

The older proprietary branch alone was not proof of VNDK 32; its associated extraction list identifies Android 11 blobs. The published custom image is the correct candidate for inspecting newer built userspace. CI verifies the actual property and inventories matching ELF binaries and configs. No automatic HAL replacement or property spoofing. VNDK 30 compatibility libraries may still be required for legacy blobs. An actual migration requires dependency closure, linker namespace checks, matching device-specific firmware, VINTF and boot testing. Do not claim the previous ext4 release meets the new minimum.

