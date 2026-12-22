# Previous 64-bit-only migration proposal — superseded

This document records an earlier proposal to force the entire SM-A207M vendor to AArch64-only. That approach is no longer the active design because no verified A207M replacements exist for the full camera stack, Widevine DRM engine, OMX service and Samsung SSG/QMI daemon.

The active implementation is a **hybrid AArch64 + ARM32 vendor**. It preserves irreplaceable A207M hardware components and only replaces services with a verified AArch64 product-build path. The Android 17 system image must include both the 64-bit runtime and /system/bin/linker plus the matching /system/lib runtime for retained ARM32 vendor processes.

Use the current design and acceptance criteria here:

- [Hybrid ABI migration inventory](arm64-only-migration-blockers.md)
- [Android 17 hybrid vendor integration](../android17/README.md)
- [Hybrid ABI policy](../android17/hybrid-abi-policy.json)

Do not use the strict zero-ELF32 gate or remove ARM32 files based on this superseded proposal. The current CI validates architecture-correct placement, preserved service wiring, embedded APK libraries and symlink integrity. Static validation does not certify a physical device boot.
