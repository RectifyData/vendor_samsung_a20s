# Android 17 / SM-A207M hybrid-ABI HAL service integration.
#
# Include this fragment from the A20s product device.mk after importing the
# vendor tree. Also include a20s-android17-boardconfig.mk from BoardConfig.mk:
# unreplaceable A207M camera, Widevine/keyprov, OMX and SSG/QMI components
# remain ARM32 and require the system's 32-bit linker/runtime.
#
# Apply patches/hardware_interfaces_cas_arm64.patch to hardware/interfaces
# before running Soong.
SOONG_CONFIG_NAMESPACES += android_hardware_audio
SOONG_CONFIG_android_hardware_audio += run_64bit
SOONG_CONFIG_android_hardware_audio_run_64bit := true

PRODUCT_PACKAGES += \
    android.hardware.audio.service \
    android.hardware.cas@1.2-service_64
