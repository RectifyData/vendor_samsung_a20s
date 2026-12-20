# Android 17 hybrid vendor integration — SM-A207M

**Status: hybrid ABI bring-up, not a 64-bit-only vendor and not boot-certified.**

The source vendor is the matched Android 11 SM-A207M A207MUBS4CWF1 payload. We keep AArch64 and ARM32 components in their correct locations instead of pretending every proprietary blob has an AArch64 replacement.

## Architecture policy

| Component | Runtime ABI | Decision |
|---|---|---|
| Audio HAL service | AArch64 | Build the AOSP service with `android_hardware_audio.run_64bit=true`; keep the existing A20M 64-bit audio implementation libraries. |
| CAS 1.2 service | AArch64 | Build the product-specific `android.hardware.cas@1.2-service_64` target and its matching init/VINTF files. |
| Camera provider and camera HAL | ARM32 | Preserve the complete A207M camera provider, `camera.msm8953.so`, sensor/ISP/EEPROM modules, chromatix and actuator payload. |
| Widevine DRM service/engine | ARM32 | Preserve the A207M DRM service and 32-bit engine; its exact Samsung provisioning partner is device-specific. |
| Samsung Widevine key-provisioning service | AArch64 | The original A207M keyprov executable is already ELF64/AArch64; keep its matching HIDL package and init file unchanged. |
| OMX media service | ARM32 | Keep the existing service until the replacement Codec2 path is built and tested end-to-end; the OMX/Codec2 migration is deferred. |
| Samsung SSG/QMI | ARM32 | Preserve `ssgqmigd` and both Samsung privileged apps with their embedded native libraries. |
| Remaining vendor blobs | Original ABI | Keep them untouched until an exact replacement is proven or a feature is deliberately retired. |

The baseline audit finds 1,346 ARM32 ELF objects: 1,329 standalone and 17 embedded in the two SSG-related APKs. These are not deleted. Some libraries have no same-basename AArch64 counterpart, particularly the camera plugins. A 64-bit generic HAL executable cannot load a 32-bit hardware implementation.

## Required Android 17 system runtime

A vendor image cannot create `/system/bin/linker`. The Android 17 system image must be built with both 64-bit and 32-bit runtime support so that the remaining ARM32 vendor services can execute.

Include [a20s-android17-boardconfig.mk](a20s-android17-boardconfig.mk) from the actual A20s `BoardConfig.mk`, after the target has selected `TARGET_ARCH := arm64`. The fragment enables:

~~~make
TARGET_SUPPORTS_64_BIT_APPS := true
TARGET_SUPPORTS_32_BIT_APPS := true
~~~

This causes the product build to include the ARM32 linker and matching system runtime libraries alongside AArch64. A system image that has only `/system/bin/linker64` is not compatible with the retained ARM32 services. Verify `/system/bin/linker`, `/system/lib`, and the vendor linker namespace in the final system image; do not infer their presence from vendor properties.

The vendor build properties now accurately advertise `arm64-v8a` plus `armeabi-v7a/armeabi`. This does not mean every vendor process is 32-bit; it records the actual mixed payload.

## Build the AArch64 service replacements

1. Use the Android 17 source tree matching the intended GSI release and the SM-A207M product/device configuration.
2. Apply [patches/hardware_interfaces_cas_arm64.patch](patches/hardware_interfaces_cas_arm64.patch) to `hardware/interfaces`. Check the patch context against the exact CAS module revision.
3. Include [a20s-android17.mk](a20s-android17.mk) from the A20s product `device.mk`.
4. Include [a20s-android17-boardconfig.mk](a20s-android17-boardconfig.mk) from the A20s `BoardConfig.mk`.
5. Build the product and confirm the following exist under `PRODUCT_OUT`:
   - `vendor/bin/hw/android.hardware.audio.service`
   - `vendor/etc/init/android.hardware.audio.service.rc`
   - `vendor/bin/hw/android.hardware.cas@1.2-service_64`
   - `vendor/etc/init/android.hardware.cas@1.2-service_64.rc`
   - `vendor/etc/vintf/manifest/android.hardware.cas@1.2-service.xml`

The assembler checks each service as an executable ELF64 little-endian AArch64 binary. It checks init declarations, and for CAS it checks the VINTF interface and instance. It replaces only the audio and CAS service paths. The camera provider and full camera stack, Widevine DRM service/engine, OMX service, and SSG/QMI remain ARM32 with their matching init files and libraries. The Samsung Widevine key-provisioning service remains in its original AArch64 ABI with its matching `widevine.keyprov` HIDL package.

Run from the vendor repository root:

~~~bash
python3 tools/build-android17-vendor.py \
    --product-out out/target/product/a20s \
    --output dist/vendor.img \
    --verify-mount
~~~

The assembler stages a copy and reconstructs a separate raw ext4 image. It does not modify the tracked Android 11 baseline. The overlay report records exact replacement hashes and explicitly reports that the result is hybrid and not boot-tested.

## Neighbouring-device donor decisions

The Qualcomm MSM8953 donor contains useful 64-bit Qualcomm pieces, but it is not a complete A207M replacement set.

- The J8 donor's 64-bit Widevine service is DRM HAL 1.2 and its Samsung key-provisioning service uses the `vendor.samsung.hardware.security.widevine.keyprovisioning` HIDL package. This A207M manifest uses `vendor.samsung.hardware.security.widevine.keyprov`. The service and key-provisioning libraries are therefore not copied into this vendor.
- The M11/A207F-derived vendor has a different firmware generation and camera module inventory. Its camera HAL and sensor stack are not a drop-in A207M replacement.
- AOSP provides generic 64-bit service targets, but it does not provide Samsung's proprietary camera sensor/ISP, Widevine keys or Samsung SSG implementation.

The donor binaries remain references for future matching work, not unverified payload imports. The existing A207M key-provisioning service is already AArch64, which is why its original binary, init file and VINTF package are retained.

## Architecture-aware library and symlink rules

- Keep ARM32 shared libraries under `/vendor/lib`; keep AArch64 shared libraries under `/vendor/lib64`.
- Keep the existing `lib/` and `lib64/` Adreno symlinks local to their own ABI trees (`egl/...`). Never point a 32-bit SONAME at a 64-bit object or vice versa.
- Preserve the Pronto module alias `/vendor/lib/modules/wlan.ko -> /vendor/lib/modules/pronto_wlan.ko`.
- Keep RFS symlinks to runtime-mounted `/data`, `/mnt/vendor/persist`, `/vendor/firmware_mnt` and `/vendor/firmware-modem`; these are mount-time targets, not missing vendor files.
- Do not create placeholder symlinks for missing factory/diagnostic executables. The source audit reports these separately; optional factory commands must be sourced from the exact firmware or deliberately kept unavailable.

Run the static checks:

~~~bash
python3 tools/validate-source.py
python3 tools/validate-arm64-integration.py
python3 tools/validate-hybrid-vendor.py
python3 tools/audit-elf-abis.py artifacts/vendor-abi-audit.json
~~~

The hybrid validator checks preserved ARM32 service executables, embedded app libraries, library-directory architecture, and internal symlink targets. The ABI inventory is retained as a diagnostic report; a zero-ELF32 gate is not the acceptance criterion for this mixed-ABI design.

## Acceptance criteria

- Audio and CAS product replacements pass the ELF64/AArch64 and init/VINTF checks.
- The rest of the A207M hardware stack stays in its original ABI-specific paths.
- No symlink crosses from `lib/` into `lib64/` or vice versa.
- Vendor ext4 reconstruction passes `e2fsck` and read-only mount verification.
- The matching Android 17 system image contains the ARM32 linker and runtime.
- The physical SM-A207M boots with SELinux enforcing; audio, camera, DRM/key provisioning, playback/recording, SSG/QMI, radio, Wi-Fi, fingerprint, NFC and power paths are tested.

Image reconstruction is not a device boot test. No release from this stage is certified as bootable until the system runtime and physical device tests pass.
