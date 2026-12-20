# Android 17 SM-A207M BoardConfig compatibility fragment.
#
# The vendor intentionally preserves hardware-critical ARM32 components that
# have no verified AArch64 replacement: camera/ISP, Widevine key provisioning,
# OMX, and Samsung SSG/QMI. The Android system image must therefore ship the
# ARM32 linker and matching /system/lib runtime in addition to AArch64.
#
# Include this from the device's BoardConfig.mk after TARGET_ARCH=arm64 is set.
TARGET_SUPPORTS_64_BIT_APPS := true
TARGET_SUPPORTS_32_BIT_APPS := true
