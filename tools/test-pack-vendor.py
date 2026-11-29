#!/usr/bin/env python3
"""Integration fixture: uses stock Git bytes, not a real Samsung vendor backup."""
import hashlib, json, os, pathlib, subprocess, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]
manifest = json.loads((ROOT / "tools/patch-manifest.json").read_text())
def run(*args):
    subprocess.run([str(a) for a in args], check=True)
def output(*args):
    return subprocess.check_output([str(a) for a in args])
with tempfile.TemporaryDirectory(prefix="a20s-test-") as td:
    d = pathlib.Path(td)
    tree = d / "fixture"
    for p in ["build.prop"] + [e["path"] for e in manifest["files"]]:
        target = tree / p
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(output("git","-C", ROOT,"show",manifest["base"]+":"+p))
    (tree / "overlay").mkdir()
    (tree / "overlay/CellBroadcastConfigOverlayPlatform.apk").write_bytes(b"fixture only")
    (tree / "unmodified").write_bytes(b"do not alter")
    (tree / "symlink").symlink_to("unmodified")
    image = d / "stock.img"
    with image.open("wb") as f:
        f.truncate(manifest["size"])
    run("mkfs.ext4","-q","-F","-d",tree,image)
    run("debugfs","-w","-R","ea_set /overlay/CellBroadcastConfigOverlayPlatform.apk security.selinux u:object_r:vendor_overlay_file:s0",image)
    run("debugfs","-w","-R","ea_set /etc/fstab.qcom user.fixture keep-me",image)
    with image.open("rb") as f:
        original = hashlib.file_digest(f,"sha256").hexdigest()
    out = d / "patched.img"
    run("bash", ROOT/"tools/pack-vendor.sh",image,out,"--expected-sha256",original)
    report = json.loads((d/"patched.img.json").read_text())
    assert report["input_sha256"] == original and report["boot_tested"] is False
    with image.open("rb") as f:
        assert hashlib.file_digest(f,"sha256").hexdigest() == original
    mnt = d/"mount"
    mnt.mkdir()
    run("mount","-t","ext4","-o","loop,ro,noload",out,mnt)
    try:
        assert (mnt/"symlink").is_symlink()
        assert (mnt/"unmodified").read_bytes() == b"do not alter"
        assert os.getxattr(mnt/"etc/fstab.qcom","user.fixture") == b"keep-me"
        for apk in ["treble-overlay-samsung-a20s.apk","treble-overlay-samsung-a20s-systemui.apk"]:
            assert os.getxattr(mnt/"overlay"/apk,"security.selinux") == os.getxattr(mnt/"overlay/CellBroadcastConfigOverlayPlatform.apk","security.selinux")
    finally:
        run("umount",mnt)
    bad = d/"bad.img"
    failure = subprocess.run(["bash",str(ROOT/"tools/pack-vendor.sh"),str(image),str(bad),"--expected-sha256","0"*64])
    assert failure.returncode != 0 and not bad.exists()
print("Synthetic ext4 integration passed; not a device boot test.")
