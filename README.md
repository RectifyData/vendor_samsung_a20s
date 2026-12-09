# Galaxy A20s experimental GSI vendor

Clean A207MUBS4CWF1 Android 11 baseline. Six redundant SELinux alias pairs removed for the previously tested system_ext policy; vendor Bluetooth firmware property is an exact string match. Corrected two ueventd syntax errors. VNDK 30, BoringSSL self-tests, stock partition layout and binary HALs remain intact. This is not a VNDK upgrade. Other GSIs may need the original alias definitions or additional policy adjustments. Invalid system APEX packages cannot be repaired here.

The reconstruct workflow builds a 960 MiB raw ext4 vendor image from the Git dump, preserving known labels and fs_config overrides and inferring other metadata. Read-only mount and e2fsck verification are mandatory before publishing a prerelease. The image is experimental, not stock-metadata-identical, not AVB signed, and not boot tested. Back up vendor before any device testing. Verify partition capacity and decompress vendor.img.gz before use.


### Pronto WLAN bring-up follow-up

The vendor dump packages the WLAN calibration/NV files in
`/vendor/firmware/wlan/prima`. The previous `ueventd.rc` search list covered
only the APNHLOS and modem firmware mounts, so firmware requests for those
packaged files could not resolve through ueventd. The search list now includes
`/vendor/firmware/`. The `pronto_wlan` module load is also moved to
`early-boot`: vendor filesystems are already mounted, and the module is
requested before the `main` service class can start WCNSS/CNSS services.

Static checks verify the search path, all four WLAN firmware files, module
vermagic, load order, and the `wlan.ko` compatibility symlink. This does not
prove a firmware handshake or network scan. The December 8 boot capture still
ends with PID 1 exiting with status 127 before vendor `early-boot`; this
vendor-side fix therefore cannot, by itself, clear that earlier system-init
failure. The installed system partition's `/init` and
`/system/bin/init` still need to be inspected.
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


## WLAN runtime power-management follow-up

The firmware-side and vendor-side Pronto configs are kept aligned on the
runtime power policy. Both set `isAndroidPsEn=1`, handing power-save decisions
to the Android/host side while retaining normal BMPS and IMPS support.

The pinned 4.9 Pronto driver uses a nonzero `gEnableModulatedDTIM` value when
the host enters its higher-DTIM state: it ignores the regular DTIM schedule
and programs the configured modulated DTIM period. The original firmware
config set this to 3, while the driver default is 0 (disabled). This can
increase buffered-packet latency while the host is suspended. The candidate
sets `gEnableModulatedDTIM=0` and restores the documented default maximum
listen-interval value of 10. It does not disable BMPS/IMPS globally.

The firmware config also used `RoamRssiDiff=3`, while the vendor-side copy
used 5. The candidate aligns both to the Qualcomm driver default of 5 dB,
reducing unnecessary roam triggers without disabling `FastRoamEnabled`.

These changes target idle/screen-off packet latency and inconsistent roaming
policy. They still require on-device testing for throughput, roaming,
reconnect stability, battery drain, and actual wake latency. The framebuffer
candidate separately logs display-thread, panel-on, fence-wait, and
backlight-restore timings without changing fence timeout semantics.
