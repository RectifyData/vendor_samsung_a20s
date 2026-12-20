# SM-A207M Android 17 hybrid-ABI vendor inventory

**Status: hybrid AArch64/ARM32 migration. The vendor is not 64-bit-only and has not been boot-certified.**

The matched source is the Android 11 SM-A207M A207MUBS4CWF1 vendor payload. The previous strict 64-bit-only plan would have required replacing or removing every ARM32 executable, shared library and embedded native object. That would discard hardware-critical functionality without verified substitutes. The current design instead migrates services with real AArch64 implementations and retains the rest in their original ARM32 paths.

## Measured baseline

The static source audit reports:

| Finding | Count |
|---|---:|
| Standalone ELF32 | 1,329 |
| Embedded ELF32 in APK/JAR/APEX/ZIP | 17 |
| **Total ELF32** | **1,346** |
| Standalone AArch64 ELF64 | 979 |
| Active init declarations referencing ELF32 executables | 7 declarations / 6 unique services |
| ELF32 libraries under `lib/` with no same-basename counterpart in `lib64/` | 749 |

The embedded files are in `ConnectionSecurityService.apk` (11 libraries) and `SSGTelemetryService.apk` (6 libraries). They are preserved; they are not stripped or re-signed as arbitrary ZIP edits.

## Replacement boundary

| Component | Current handling | Why |
|---|---|---|
| Audio HAL process | AArch64 product-built service | AOSP audio service supports the `run_64bit` Soong configuration; A20M audio implementation libraries already include their own 64-bit side. |
| CAS 1.2 process | AArch64 product-built service | Build a separate product-specific `_64` service and retain the matched CAS plugin/VINTF wiring. |
| Camera provider | Keep A207M ARM32 stack | `camera.msm8953.so`, sensor/ISP modules, EEPROM plugins, chromatix and actuators are a single hardware-specific chain. A generic AOSP provider cannot load these ARM32 modules. |
| Widevine DRM service/engine | Keep A207M ARM32 | The DRM 1.3 service and `lib/mediadrm/libwvdrmengine.so` remain ARM32. The J8 donor exposes a 64-bit DRM 1.2 engine, but its Samsung provisioning package is not an exact match. |
| Samsung Widevine key provisioning | Already AArch64 | The original A207M `vendor.samsung.hardware.security.widevine.keyprov@1.0-service` is already ELF64/AArch64 and must be kept unchanged with its matching HIDL package. |
| OMX | Keep ARM32 for now | Do not remove it until a product-built Codec2 service, VINTF/media XML, component store and actual playback/recording are validated together. |
| Samsung SSG/QMI | Keep ARM32 | The available MSM8953 donor's `ssgqmigd` is also ARM32. The two privileged APKs carry ARM32 JNI dependencies. |
| Other 32-bit files | Preserve | Retire only after tracing DT_NEEDED, init, JNI, XML/plugin references and runtime dlopen paths, with feature impact reviewed. |

The current vendor payload is not modified by the Android 17 image assembler. It replaces only the audio and CAS service paths in a temporary staged tree after verifying the exact Android product output.

## Android 17 system requirement

A vendor partition cannot provide the system interpreter named by a 32-bit ELF's `PT_INTERP`. The retained ARM32 services use `/system/bin/linker`, so the target Android 17 system image must contain:

- `/system/bin/linker` (ARM32),
- the matching `/system/lib` Bionic/runtime libraries,
- 32-bit vendor linker namespaces and compatible VNDK dependencies,
- AArch64 linker/runtime in parallel.

Include `android17/a20s-android17-boardconfig.mk` from the A20s BoardConfig after selecting `TARGET_ARCH := arm64`. It enables both `TARGET_SUPPORTS_64_BIT_APPS` and `TARGET_SUPPORTS_32_BIT_APPS`. A GSI containing only `linker64` cannot run the preserved camera, Widevine DRM, OMX or SSG/QMI processes; the Samsung key-provisioning process is already AArch64. The vendor ABI properties now advertise the two architectures honestly.

## Link and path integrity

The vendor has separate architecture trees:

- `lib/` contains ARM32 libraries.
- `lib64/` contains AArch64 libraries.
- Adreno symlinks inside both trees use relative `egl/` targets and remain local to their ABI.
- `lib/modules/wlan.ko` remains an alias to the single packaged `/vendor/lib/modules/pronto_wlan.ko`.
- RFS links into `/data`, `/mnt/vendor/persist` and firmware mountpoints are runtime targets. They must not be replaced with fake files in the vendor image.

The hybrid validator rejects unresolved internal links and any cross-ABI symlink. It deliberately allows known runtime mount targets.

## CI acceptance criteria

The old strict `--require-64-bit-only` gate is no longer the acceptance gate for this hybrid vendor. CI instead verifies:
1. vendor ABI properties match the retained 32-bit and 64-bit payload;
2. camera, Widevine DRM, OMX and SSG/QMI active service declarations still point to their original ELF32 binaries; the A207M Widevine key-provisioning service remains ELF64;
3. the two embedded Samsung APKs retain all 17 native ELF32 libraries;
4. `lib/` contains ARM32 shared objects and `lib64/` contains AArch64 objects;
5. internal symlinks resolve without crossing ABI directories;
6. BoringSSL uses the AArch64 self-test and no self-test init file forces a reboot.

The ELF inventory is still uploaded so any newly introduced ARM32 or non-AArch64 files remain visible. This is a hybrid build, not a zero-ELF32 result.

## Runtime validation still required

- Build Android 17 with the matching 32-bit runtime; inspect `/system/bin/linker` and `/system/lib` in the final system image.
- Boot on the SM-A207M with SELinux enforcing and inspect linker namespace failures and AVCs.
- Verify audio and CAS AArch64 replacements register.
- Verify camera sensor discovery and all camera modes.
- Verify Widevine playback and Samsung key provisioning.
- Verify OMX playback/recording, SSG/QMI, telephony, Wi-Fi, display, fingerprint, NFC and power management.

A successful ext4 reconstruction or static validation is not proof of a working system boot.
