# Galaxy A20s experimental GSI vendor

**Migration mode: hybrid AArch64/ARM32 compatibility.** This is the matched Android 11 SM-A207M vendor baseline, not a 64-bit-only image. The vendor ABI properties advertise both AArch64 and ARM32 because the original A207M camera, Widevine DRM, OMX and Samsung SSG/QMI stacks still require ARM32. The A207M Samsung Widevine key-provisioning service is already AArch64. The 32-bit BoringSSL self-test binary remains removed; the retained 64-bit self-test logs failures without forcing a reboot. The audit reports 1,346 ARM32 ELF objects (1,329 standalone plus 17 inside two APKs), and these are deliberately preserved until exact hardware-compatible replacements exist. See [the hybrid migration inventory](docs/arm64-only-migration-blockers.md).

The Android 17 readiness workflow validates the hybrid ABI layout, preserved service paths, embedded native code, library architectures and symlink integrity. The system image must also provide `/system/bin/linker` and the matching `/system/lib` ARM32 runtime; a vendor image cannot supply those system files. The audio and CAS service processes can be rebuilt as AArch64 from the actual Android product output. The matched A207M Widevine key-provisioning daemon is already AArch64. Other unreplaceable hardware stacks remain in their original ABI-specific paths rather than being deleted or linked across ABI boundaries.

The rest of this repository records the prior GSI bring-up edits: six redundant SELinux alias pairs remain removed for the previously tested system_ext policy; the vendor Bluetooth firmware property is an exact string match; two ueventd syntax errors are corrected. VNDK 30, stock partition layout and binary HAL baseline are otherwise retained. This is not a VNDK upgrade. Other GSIs may need the original alias definitions or additional policy adjustments. Invalid system APEX packages cannot be repaired here.

The reconstruct workflow builds a 960 MiB raw ext4 vendor image from the Git dump, preserving known labels and fs_config overrides and inferring other metadata. Read-only mount and e2fsck verification are mandatory before publishing a prerelease. The image is experimental, not stock-metadata-identical, not AVB signed, and not boot tested. Back up vendor before any device testing. Verify partition capacity and decompress vendor.img.gz before use.

Every successful reconstruction uploads the raw image, checksum, vendor audit and hybrid-ABI link report as a GitHub Actions artifact. The workflow also attempts to publish a tagged experimental prerelease. When the workflow's default token cannot create releases, set a repository Actions secret named `GH_RELEASE_TOKEN` with Contents: write permission; the verified Actions artifact remains available either way.


## Android 17 AArch64 HAL integration

The first service-replacement stage and image assembler are documented in [android17/README.md](android17/README.md). They build AArch64 audio and CAS service replacements from the actual Android product output, stage them over the matched A20M vendor baseline, and reconstruct an image. The camera provider, Widevine DRM engine, OMX and SSG/QMI retain their original ARM32 binaries; the A207M Samsung Widevine key-provisioning service is already AArch64. CI validates the hybrid ABI boundary and architecture-aware symlinks rather than requiring the deletion of irreplaceable hardware components.

### Pronto WLAN bring-up follow-up

The vendor dump packages the WLAN calibration/NV files in
`/vendor/firmware/wlan/prima`. The previous `ueventd.rc` search list covered
only the APNHLOS and modem firmware mounts, so firmware requests for those
packaged files could not resolve through ueventd. The search list now includes
`/vendor/firmware/`. The `pronto_wlan` module load runs from `early-boot`
after vendor mounts, but uses Android init's `exec_background` command.
Module insertion can wait on firmware or hardware; running it synchronously
with `exec` would stop init from processing later boot actions until modprobe
exits. The existing five-second waits remain bounded and WCNSS/CNSS startup
still depends on the actual module and device nodes appearing.

Static checks verify the asynchronous load command, reject the blocking
variant, and verify the search path, all four WLAN firmware files, module
vermagic, and the `wlan.ko` compatibility symlink. This prevents a stalled
Pronto module insertion from holding init's action queue indefinitely; it
does not prove a firmware handshake or network scan. The December 8 boot
capture still ends with PID 1 exiting with status 127 before vendor
`early-boot`; this vendor-side change cannot fix that earlier failure.
## Brightness and WLAN startup follow-up

The physical MDSS panel exposes its backlight through
`/sys/class/leds/lcd-backlight/brightness`. The vendor ueventd rules now
assign that control to `system:system` with mode `0664`, allowing the
Samsung lights HAL to apply Android brightness-slider updates. Existing
SELinux labeling and write access for `hal_light_default` are retained.

Wi-Fi startup now waits, with a bounded five-second timeout per path, for the
Pronto module (`/sys/module/wlan`) and the two built-in WCNSS character
devices before the WCNSS service definitions are reached. Static checks also
cover their ueventd ownership, SELinux device labels, and the legacy Wi-Fi HAL.
This is a startup-order hardening change, not proof of a successful firmware
handshake or scan; the attached December 8 capture is from TWRP for its live
logs and does not include a complete Android userspace Wi-Fi startup trace.

## Unencrypted bring-up preview

Removes only `fileencryption=ice` from the vendor userdata fstab entry for experimental GSI testing, in response to `enablefilecrypto_failed` (K00R). This does not decrypt previously encrypted data. Back up data before testing; a clean unencrypted userdata filesystem may be necessary. Do not use this build for sensitive data. No automatic formatting or changes to EFS, keys, or crypto self-tests. Other system or boot fstab/init rules may still enforce encryption. Firmware mountpoint directories are restored during reconstruction.

## Consolidated vendor audit

Test3 and Test4: remove four legacy mkdir commands targeting GSI root symlinks/read-only directories, omit absent optional WiGig module, preserve the entire audio module load and verify every listed audio module and dependency. Reconstruct all vendor fstab mountpoints and the optional sysconfig directory. The release includes `vendor-audit.json`, covering init services/imports, XML, module aliases, unresolved symlinks and encryption commands across the dump. Findings are diagnostic, not proof of hardware failure; optional imports and external symlinks are not automatically removed. The long Test4 stall, missing system-side metadata mount, kernel cgroup/binderfs features, system-side init encryption requests and target-specific SELinux are unresolved runtime dependencies. No partition layout, firmware, keys, EFS, or kernel changes.

Test7: apply the stock wifi.rc owner system (1000), group wifi (1010), and mode 0664 for `etc/wifi/indoorchannel.info` at image construction instead of attempting chown/chmod after mounting vendor read-only. Preserve all regulatory data bytes. Missing AbovCapSense.BIN is not replaced with an unrelated sensor image; obtain the exact original model firmware if needed. The watchdogd denial is against a regular tmpfs inode, not a verified watchdog character device; no permissive rule is added. Network BPF loader is system-side and may reject the real 4.9 kernel version. No boot-success claim.


## Kernel-matched Pronto module

The stock Android 11 `pronto_wlan.ko` cannot be reused with a rebuilt
`4.9.227-perf-22853213` kernel when its `module_layout` CRC differs.
The vendor reconstruction workflow now accepts an exact
`RectifyData/TestKernel` GitHub release tag through
`workflow_dispatch → kernel_release_tag`. It downloads the module and its
ABI manifest, checks module vermagic and the `module_layout` CRC, then
replaces only `lib/modules/pronto_wlan.ko` before reconstructing the ext4
image. The existing `wlan.ko` symlink, module load list, dependency file,
firmware, and calibration files are preserved.

Use the regular kernel release generated by the Pronto-enabled kernel CI,
not an older release or the vendor's original prebuilt module. A successful
static build and ABI check still require device-side verification of the
WCNSS firmware handshake, CNSS daemon startup, and Wi-Fi scanning.
