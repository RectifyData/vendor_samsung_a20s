# A20s 64-bit-only vendor migration status

## Target

The target system is intentionally AArch64-only: it has `/system/bin/linker64` but no `/system/bin/linker`. An ARM ELF32 vendor process cannot be started by that system. This port must therefore move every runtime vendor service and every library it loads to AArch64. Merely removing the 32-bit ABI property is not a complete conversion.

## Completed in this branch

- Vendor ABI advertisement is restricted to `arm64-v8a`.
- The 32-bit BoringSSL self-test executable and its init service are removed.
- The AArch64 BoringSSL self-test and its `reboot_on_failure` protection remain.
- CI checks the ABI properties and verifies that the retained BoringSSL test is ELF64/AArch64.
- CI emits `vendor-abi-audit.json`, which inventories ELF class, active init service architecture, ELF interpreter and DT_NEEDED entries.

Static checks pass. This does **not** certify a device boot and does **not** mean the complete vendor payload is already AArch64-only.

## Audit of the current stock vendor payload

The CI audit of the unmodified source payload found:

| Measure | Count |
|---|---:|
| Standalone ELF32 files in Android userland paths | 1,329 |
| ELF32 native libraries embedded in vendor APKs | 17 |
| **Total ELF32 files, including APK contents** | **1,346** |
| Standalone ELF64/AArch64 files | 979 |
| ELF32 libraries under `vendor/lib` with no same-basename file under `vendor/lib64` | 749 |
| 32-bit init-service declarations | 7 |
| Unique 32-bit init-service names | 6 |
| APKs containing 32-bit native libraries | 2 |

The audio service is declared twice; the later `init.qcom.rc` declaration uses `override`. The seven declarations are therefore six unique launch targets.

## Runtime service migration

| Service | Existing payload | AArch64 path | Remaining blocker |
|---|---|---|---|
| Audio HAL | 32-bit `android.hardware.audio.service` | Build the AOSP audio HIDL service with `android_hardware_audio.run_64bit=true`; the vendor tree already contains 64-bit audio HAL implementation libraries under `lib64/hw`. | The 64-bit service must be built into the target vendor image and tested against this vendor's audio implementation. |
| Camera provider | 32-bit `android.hardware.camera.provider@2.4-service` | AOSP provides `android.hardware.camera.provider@2.4-service_64`; the vendor tree also contains 64-bit camera HIDL/QTI libraries under `lib64/hw`. | The actual legacy module `lib/hw/camera.msm8953.so` is ELF32 and has no matching `lib64/hw` module. Replacing only the service wrapper will not make that camera HAL load in a 64-bit process. A matching AArch64 camera HAL is required. |
| CAS | 32-bit `android.hardware.cas@1.2-service` | Build the AOSP CAS service as 64-bit; a 64-bit ClearKey CAS plugin is present under `lib64/mediacas`. | Confirm the target Android branch's CAS module selection and verify plugin discovery at runtime. |
| Widevine DRM | 32-bit `android.hardware.drm@1.3-service.widevine` | Keep the already-present 64-bit ClearKey DRM service available. | `libwvdrmengine.so` exists only under `lib/mediadrm`; there is no AArch64 Widevine engine under `lib64/mediadrm`. A compatible 64-bit Widevine engine is needed to preserve Widevine. Do not substitute a random device's DRM blob. |
| Media OMX | 32-bit `android.hardware.media.omx@1.0-service` | Replace the legacy OMX path with the Android Codec2 service path and the 64-bit Samsung Codec2 component store already present in `lib64`. | The AOSP OMX service is explicitly compiled 32-bit and is unsupported in 64-bit-only builds. Codec2 service, VINTF and codec XML configuration must be matched to the target system branch. |
| Qualcomm SSG QMI daemon | 32-bit `ssgqmigd` | Obtain a compatible AArch64 `ssgqmigd64` from the same platform/software family, or port the daemon if source is available. | No A20s/SDM450-matched AArch64 daemon has been verified. Removing it without replacement could affect Qualcomm connection-security integration. |
| SSG application JNI | 17 ELF32 libraries in `ConnectionSecurityService.apk` and `SSGTelemetryService.apk` | Rebuild the JNI modules for AArch64 from matching source and package both APKs with arm64 libraries, or deliberately remove both services as part of a reviewed SSG feature retirement. | No matching AArch64 JNI payload has been verified. These files are hidden inside APK archives, not visible in a normal `vendor/lib64` listing. |

## What must not be done

- Do not add a 32-bit linker to the system; that contradicts the target architecture.
- Do not remove all ELF32 files before service and dynamic-library dependency closure is resolved.
- Do not point init at an assumed `*_64` filename unless the binary is actually built and packaged.
- Do not copy camera, Widevine or secure-service binaries from unrelated devices without ABI, dependency, firmware and hardware compatibility checks.
- Do not disable the BoringSSL reboot safeguard. Only the unsupported 32-bit invocation is removed.

## Final-image audit gate

The diagnostic CI run scans standalone ELF files and native ELF members embedded in APK, JAR, APEX, CAPEX and ZIP files. The current source baseline contains 17 additional 32-bit libraries hidden in two APKs: `ConnectionSecurityService.apk` and `SSGTelemetryService.apk`.

After producing a candidate vendor tree or image root, run:

```sh
python3 tools/audit-elf-abis.py --require-64-bit-only artifacts/vendor-abi-final.json
```

That strict mode returns a failure unless all scanned Android userland ELF files are AArch64. The routine CI run intentionally remains diagnostic against the untouched baseline, so it can inventory blockers without pretending the current vendor tree is already converted.

## Completion criteria

A release candidate is not a 64-bit-only vendor until all of the following are true:

1. The final vendor image has zero ELF32 executables and shared objects in runtime search paths.
2. Every init service and init `exec` action references an existing ELF64/AArch64 binary.
3. Every DT_NEEDED and dynamically loaded vendor library resolves to ELF64/AArch64.
4. The final VINTF manifest and codec configuration describe the selected 64-bit services (including the Codec2 migration).
5. A device boot test confirms audio, camera, playback/encoding, DRM policy, radio, fingerprint and secure services that are intended to remain supported.

## Upstream build references

- Audio service exposes the `android_hardware_audio.run_64bit` Soong option: https://android.googlesource.com/platform/hardware/interfaces/+/refs/heads/master/audio/common/all-versions/default/service/Android.bp
- Camera provider has a dedicated 64-bit `android.hardware.camera.provider@2.4-service_64` target: https://android.googlesource.com/platform/hardware/interfaces/+/refs/heads/master/camera/provider/2.4/default/Android.bp
- The AOSP OMX service is fixed to 32-bit: https://android.googlesource.com/platform/frameworks/av/+/master/services/mediacodec/Android.bp
- AOSP's vendor product configuration explicitly excludes OMX from 64-bit-only builds: https://android.googlesource.com/platform/build/+/master/target/product/base_vendor.mk
- AOSP CAS service module: https://android.googlesource.com/platform/hardware/interfaces/+/refs/heads/master/cas/1.2/default/Android.bp

**Status: partial source correction + passing static audit; full AArch64 vendor port and hardware validation remain outstanding.**
