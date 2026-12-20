# Android 17 AArch64 vendor migration — SM-A207M

This folder contains the first reproducible service-ABI migration stage for the
Galaxy A20s SM-A207M. It is not a completed vendor rewrite and must not be
described or flashed as an Android 17-ready vendor image.

## What this stage replaces

The Android 11 A207M vendor baseline contains vendor service executables that
cannot run on a system image which has no 32-bit linker. This stage replaces
three service executables with AArch64 binaries built by the matching Android
product build:

| Service | AOSP build selection | Replacement |
| --- | --- | --- |
| Audio HAL service | android_hardware_audio run_64bit=true | android.hardware.audio.service (same installed path) |
| Camera provider | android.hardware.camera.provider@2.4-service_64 | explicit AArch64 _64 variant |
| CAS 1.2 | device patch adds android.hardware.cas@1.2-service_64 | explicit AArch64 _64 variant |

The camera module already has an upstream 64-bit target and init file. The
audio module has an upstream Soong configuration switch that selects
64-bit compilation. AOSP's CAS 1.2 defaults still use prefer32, so this
project adds a separate 64-bit module rather than changing the default for
every Android product.

A device-product make fragment is supplied at a20s-android17.mk. The CAS
patch is at patches/hardware_interfaces_cas_arm64.patch.

## Build the service modules first

1. Use the Android 17 source tree matching the target GSI release and the
   A20s product/device configuration.
2. Apply patches/hardware_interfaces_cas_arm64.patch to
   hardware/interfaces. Do not apply it to a different CAS module version
   without checking the context.
3. Include a20s-android17.mk from the SM-A207M product device.mk.
4. Build the product so that the following files exist under PRODUCT_OUT:
   - vendor/bin/hw/android.hardware.audio.service
   - vendor/etc/init/android.hardware.audio.service.rc
   - vendor/bin/hw/android.hardware.camera.provider@2.4-service_64
   - vendor/etc/init/android.hardware.camera.provider@2.4-service_64.rc
   - vendor/bin/hw/android.hardware.cas@1.2-service_64
   - vendor/etc/init/android.hardware.cas@1.2-service_64.rc

The assembler refuses a missing file, non-executable service, non-ELF file,
ELF32 file, non-little-endian file, or non-AArch64 ELF. It also checks the
service name and executable path inside each init file.

## Assemble a staged vendor image

Run from a Linux build environment with the repository dependencies already
installed. PRODUCT_OUT is the Android product output directory, for example
out/target/product/a20s.

~~~bash
python3 tools/build-android17-vendor.py \
    --product-out out/target/product/a20s \
    --output dist/vendor.img \
    --verify-mount
~~~

The assembler copies the tracked vendor baseline into a temporary staging
tree, replaces only the three mapped service binaries and init definitions,
then invokes reconstruct-vendor.py using that staged root. The tracked stock
vendor payload is not edited in place. A sidecar JSON records the exact input
hashes and build state.

The audio service path is unchanged. The device init.qcom.rc override is
preserved, so the Samsung/Qualcomm-specific groups and restart behavior remain
in effect while the module binary comes from the Android 17 AArch64 build.
The old camera and CAS service definitions are removed from the staged tree;
their _64 module init files are copied from PRODUCT_OUT. The CAS service's
generated VINTF fragment is copied and checked for
android.hardware.cas@1.2::IMediaCasService/default, so init registration and
VINTF declaration remain in sync.

## What this does not solve

The strict ABI report for this vendor baseline still identifies 1,346 ARM32
ELF objects, including embedded native libraries. This first stage only
replaces audio, camera-provider and CAS service processes.

Still unresolved and intentionally not deleted or substituted:

- Widevine DRM: requires the matching A207M AArch64 DRM service and compatible
  proprietary engine/key-provisioning dependencies. The A207F Android 10
  donor tree is not a drop-in substitute for the A207M Android 11 vendor.
- OMX/Codec2: the vendor contains 64-bit Samsung Codec2 libraries and
  registration XML, but that does not prove a 64-bit Codec2 service and its
  components work with this device. Do not remove OMX until the replacement
  service, VINTF, XML, component loading, media playback and recording are
  tested against the actual kernel and gralloc/ION implementation.
- SSG/QMI: ssgqmigd still needs a source-built or verified AArch64 replacement,
  or a reviewed feature retirement decision. It is not silently disabled.
- Remaining ARM32 ELF files: each must be traced through active init services,
  DT_NEEDED, JNI, plugin/config references, APK contents and runtime dlopen.
  Files may be retired only after proving they are unused and documenting the
  feature impact.

Do not remove the ARM32 files in bulk, fake a VNDK level, borrow blobs from a
different model, weaken SELinux, or bypass BoringSSL checks. Keep the
strict AArch64-only ABI gate failing until the whole staged payload passes.

## Acceptance criteria

- The three replacement service executables pass the ELF64/AArch64 check.
- Their init service names and executable paths match the manifest.
- The image reconstructs, passes e2fsck and read-only mount verification.
- The complete staged tree passes the strict ELF audit after the remaining
  blockers are resolved.
- The physical SM-A207M boots the intended Android 17 build with SELinux
  enforcing, then audio, camera, CAS/DRM, media, radio, Wi-Fi, fingerprint,
  NFC and power-management paths are individually tested.

Image reconstruction is not a device boot test. No image from this stage is
certified as bootable until those physical tests are complete.

## Upstream AOSP references

- Audio 64-bit configuration:
  https://android.googlesource.com/platform/hardware/interfaces/+/refs/heads/main/audio/common/all-versions/default/service/Android.bp
  https://android.googlesource.com/platform/hardware/interfaces/+/150dded787009b6e84e02dca11a593c5deba0e01
- Camera provider 64-bit module:
  https://android.googlesource.com/platform/hardware/interfaces/+/refs/heads/main/camera/provider/2.4/default/Android.bp
- CAS 1.2 service defaults (prefer32):
  https://android.googlesource.com/platform/hardware/interfaces/+/refs/heads/main/cas/1.2/default/Android.bp
