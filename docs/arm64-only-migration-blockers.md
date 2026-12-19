# SM-A207M Android 17: 64-bit-only vendor migration blockers

**Status: blocked. No 64-bit-only vendor image has been produced or boot-tested.**

The current source tree is a proprietary Android 11 vendor dump, not an Android product/device build tree. It contains the raw ARM32 binaries; it does not contain the source projects needed to rebuild all vendor daemons or the Android platform build configuration needed to install replacement HAL services. A vendor ext4 reconstruction is therefore not the same thing as a completed ABI migration.

## Measured baseline

The static audit attached to the December 19, 2026 main-branch run reports:

| Finding | Count |
|---|---:|
| Standalone ELF32 | 1,329 |
| Embedded ELF32 in APK/JAR/APEX/ZIP | 17 |
| **Total ELF32** | **1,346** |
| Standalone AArch64 ELF64 | 979 |
| Active init service declarations pointing to ELF32 | 7 declarations / 6 unique services |
| ELF32 files under lib/ without a same-basename file under lib64/ | 749 |

The ELF32 files are ARM (ELF machine 40), and the recorded program interpreter is /system/bin/linker. The Android 17 system under test has /system/bin/linker64 but no 32-bit linker. The ABI property list in build.prop does not transform ARM32 objects into AArch64 objects.

## Active service blockers

| Vendor service | Current executable | Required work |
|---|---|---|
| Audio HAL | bin/hw/android.hardware.audio.service (32-bit) | Rebuild the AOSP audio service for 64-bit and keep the A20s-specific 64-bit audio implementation libraries. The AOSP audio service module supports the android_hardware_audio.run_64bit Soong config switch. |
| Camera provider | bin/hw/android.hardware.camera.provider@2.4-service (32-bit) | Build/package the AOSP android.hardware.camera.provider@2.4-service_64 target and update the vendor service wiring to that executable. The existing vendor tree does contain 64-bit camera provider implementation libraries; this still needs runtime validation against the A20s sensors and camera stack. |
| CAS | bin/hw/android.hardware.cas@1.2-service (32-bit) | Rebuild the AOSP CAS service for arm64. Its current upstream defaults use compile_multilib: prefer32, so the platform source/build definition must be patched to force 64-bit on this product. Preserve and test the 64-bit ClearKey plugin. |
| Widevine | bin/hw/android.hardware.drm@1.3-service.widevine (32-bit) | No verified AArch64 Widevine engine/service dependency set is present in this vendor dump. Requires an A20s-compatible 64-bit proprietary Widevine stack; do not substitute blobs from another device. |
| OMX | bin/hw/android.hardware.media.omx@1.0-service (32-bit) | Do not attempt to convert the OMX service to 64-bit: AOSP keeps the OMX service 32-bit. Migrate the device media stack to Codec2 and verify its 64-bit component-store service, components, codec XML, seccomp policy and VINTF registration. The vendor tree already has Samsung Codec2 libraries, XML and a C2 manifest fragment, but those files alone do not prove the C2 service is runnable. |
| Samsung QMI/SSG | bin/ssgqmigd (32-bit) | Requires a verified AArch64 build and the matching arm64 JNI/runtime dependencies for Connection Security/SSG, or an explicit feature-retirement decision. Do not silently disable it. |

The duplicated audio init declaration in etc/init/hw/init.qcom.rc must also be reconciled with the dedicated audio service rc during the rebuild; a duplicate service declaration must not survive as a second stale 32-bit launch path.

## APK-native code blockers

The 17 embedded ARM32 libraries are in:

- app/ConnectionSecurityService/ConnectionSecurityService.apk (11 native libraries).
- app/SSGTelemetryService/SSGTelemetryService.apk (6 native libraries).

These must be rebuilt from the corresponding app/JNI source for arm64 and the resulting privileged APKs signed and packaged through the proper product build. Deleting the libraries from the APK or editing/re-signing these privileged apps as an arbitrary ZIP operation is not a safe migration.

## Remaining 1,329 standalone ELF32 files

The strict audit scans vendor app/, bin/, framework/, lib/, lib64/, odm/ and overlay/. Some 32-bit entries may be dormant utilities, but 749 files under lib/ have no same-basename AArch64 counterpart in lib64/. Each library must be traced against ELF DT_NEEDED dependencies, init service paths, app JNI loads, XML/plugin declarations and runtime dlopen paths. Only proven-unreferenced artifacts may be retired. Required libraries need source rebuilds or exact A20s arm64 equivalents. A filename match alone does not establish ABI compatibility.

## Platform/device integration required

This vendor repository has no BoardConfig.mk, device.mk, proprietary-files manifest or Android.bp/Android.mk product integration. The following work must be done in the actual A20s Android 17 device/platform build tree:

1. Set the audio service Soong config to build the 64-bit target.
2. Package the 64-bit camera provider target and reconcile its init/VINTF wiring.
3. Patch the CAS service module to build arm64 instead of prefer32.
4. Replace OMX service registration with the tested 64-bit Codec2 service path and correct VINTF/media XML.
5. Build or obtain verified A20s-compatible AArch64 Widevine and SSG/QMI components, including the app JNI dependencies.
6. Resolve every remaining 32-bit ELF and remove only proven-unused ones.
7. Reconstruct the vendor image and run the strict ABI gate against the actual final image, not only the Git source.
8. Boot on the SM-A207M with SELinux enforcing; verify audio, camera, DRM, media playback, radio/SSG, Wi-Fi, and system services.

## CI acceptance criteria

The Android 17 vendor workflow now runs the strict gate:

    python3 tools/audit-elf-abis.py artifacts/vendor-abi-audit.json --require-64-bit-only

It must report zero ELF32, zero non-AArch64 ELF, and no 32-bit init service target. The workflow uploads the diagnostic JSON before failing the gate, so the blocker report remains available on red runs. A green static audit is still not a device boot test.

## Safety boundary

This change does not add a 32-bit linker, delete the remaining 1,346 ARM32 payloads, replace proprietary components with unrelated-device blobs, relax SELinux, or claim the boot failure is fixed. The earlier PID 1 status-127 capture occurred before the vendor early-boot sequence; that log alone does not prove this vendor ABI inventory caused PID 1 to exit. The installed system's /init and /system/bin/init interpreter/ELF headers still need independent verification.
