#!/usr/bin/env python3
"""Patch only a verified raw ext4 backup; never flash or rebuild a filesystem."""
import argparse, hashlib, json, os, shutil, stat, subprocess, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((ROOT / "tools/patch-manifest.json").read_text())
APKS = ["treble-overlay-samsung-a20s.apk", "treble-overlay-samsung-a20s-systemui.apk"]

def run(*args):
    return subprocess.check_output([str(x) for x in args], text=True).strip()

def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def blob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()

def regular(root, name):
    p = root / name
    if p.resolve() != p or not p.is_file() or p.is_symlink():
        raise ValueError(f"Not a regular non-symlink path: {p}")
    return p

def meta(p):
    s = p.stat()
    return (s.st_uid, s.st_gid, stat.S_IMODE(s.st_mode),
            {k: os.getxattr(p, k) for k in os.listxattr(p)})

def replace_in_place(p, data):
    before = meta(p)
    if p.stat().st_nlink != 1:
        raise ValueError(f"Refusing shared inode: {p}")
    with p.open("r+b") as f:
        f.write(data)
        f.truncate()
        f.flush()
        os.fsync(f.fileno())
    if meta(p) != before:
        raise RuntimeError(f"File metadata changed: {p}")
    if p.read_bytes() != data:
        raise RuntimeError(f"Readback mismatch: {p}")

def checked_inputs(mount):
    report = {}
    prop = regular(mount, "build.prop").read_bytes()
    if blob(prop) != "d2fe03f625db719d5556e63593dbec666d2dbb7c":
        raise ValueError("build.prop does not match the stock Git blob")
    if b"samsung/a20sub/a20s:11/RP1A.200720.012/A207MUBS4CWF1:user/release-keys" not in prop:
        raise ValueError("Firmware mismatch")
    for entry in MANIFEST["files"]:
        p = regular(mount, entry["path"])
        data = p.read_bytes()
        if blob(data) != entry["oldBlob"]:
            raise ValueError(f"Stock blob mismatch: {entry['path']}")
        report[entry["path"]] = {"before_sha256": hashlib.sha256(data).hexdigest()}
    return report

def mount_image(image, where, readonly):
    # No journal replay while inspecting the original/copy read-only.
    opts = "loop,ro,noload,nosuid,nodev,noexec,noatime" if readonly else "loop,rw,nosuid,nodev,noexec,noatime"
    run("mount", "-t", "ext4", "-o", opts, image, where)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("backup", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--expected-sha256", default="")
    a = ap.parse_args()
    if os.geteuid() != 0:
        ap.error("Root and working loop mounts required; use a Linux VM or supported Colab runtime")
    src, out = a.backup.resolve(strict=True), a.output.resolve()
    if not src.is_file() or src == out or out.exists():
        ap.error("Use a regular input backup and a new output filename")
    if src.stat().st_size != MANIFEST["size"]:
        ap.error("Unexpected raw image size; do not resize or convert automatically")
    input_hash = digest(src)
    print("Input SHA-256:", input_hash, flush=True)
    if a.expected_sha256 and input_hash.lower() != a.expected_sha256.lower():
        ap.error("Input SHA-256 mismatch")
    if run("blkid", "-p", "-s", "TYPE", "-o", "value", src) != "ext4":
        ap.error("Not raw ext4")
    run("losetup", "-f")
    run("e2fsck", "-fn", src)
    for name in APKS:
        regular(ROOT, "overlay/" + name)
    run("bash", ROOT / "tools/verify-overlays.sh")
    run("python3", ROOT / "tools/validate-source.py")
    out.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(out.parent).free < src.stat().st_size:
        ap.error("Insufficient output disk space")
    with tempfile.TemporaryDirectory(prefix="a20s-pack-", dir=out.parent) as work:
        work = Path(work)
        temp = work / "vendor.img"
        mount = work / "mount"
        mount.mkdir()
        shutil.copyfile(src, temp)
        if digest(temp) != input_hash:
            raise RuntimeError("Backup copy hash mismatch")
        mount_image(temp, mount, True)
        try:
            report = checked_inputs(mount)
            template = regular(mount, "overlay/CellBroadcastConfigOverlayPlatform.apk")
            template_meta = meta(template)
            if "security.selinux" not in template_meta[3]:
                raise RuntimeError("No SELinux label on stock overlay template; refuse to invent labels")
            for name in APKS:
                if os.path.lexists(mount / "overlay" / name):
                    raise ValueError(f"Overlay already present: {name}")
        finally:
            run("umount", mount)
        mount_image(temp, mount, False)
        try:
            checked_inputs(mount)
            for entry in MANIFEST["files"]:
                name = entry["path"]
                p = regular(mount, name)
                if entry.get("delete"):
                    p.unlink()
                    report[name]["deleted"] = True
                else:
                    data = regular(ROOT, name).read_bytes()
                    replace_in_place(p, data)
                    report[name]["after_sha256"] = digest(p)
            for name in APKS:
                p = mount / "overlay" / name
                run("cp", "--attributes-only", "--preserve=all", template, p)
                if meta(p) != template_meta:
                    raise RuntimeError("Cannot preserve overlay metadata")
                replace_in_place(p, regular(ROOT, "overlay/" + name).read_bytes())
                report["overlay/" + name] = {"after_sha256": digest(p)}
            run("sync", "-f", mount)
        finally:
            run("umount", mount)
        run("e2fsck", "-fn", temp)
        mount_image(temp, mount, True)
        try:
            for name, entry in report.items():
                if entry.get("deleted"):
                    if os.path.lexists(mount / name):
                        raise RuntimeError("Deleted file reappeared")
                elif digest(regular(mount, name)) != entry["after_sha256"]:
                    raise RuntimeError(f"Post-unmount verification failed: {name}")
        finally:
            run("umount", mount)
        if temp.stat().st_size != MANIFEST["size"] or digest(src) != input_hash:
            raise RuntimeError("Image geometry or original backup changed")
        output_hash = digest(temp)
        provenance = {"firmware": MANIFEST["firmware"], "input_sha256": input_hash,
            "output_sha256": output_hash, "source_commit": run("git", "-C", ROOT, "rev-parse", "HEAD"),
            "size": temp.stat().st_size, "files": report, "boot_tested": False,
            "avb_resigned": False}
        # Link without overwriting any existing output.
        os.link(temp, out)
        out.with_name(out.name + ".sha256").write_text(output_hash + "  " + out.name + "\n")
        out.with_name(out.name + ".json").write_text(json.dumps(provenance, indent=2) + "\n")
        print(json.dumps(provenance, indent=2))

if __name__ == "__main__":
    main()
