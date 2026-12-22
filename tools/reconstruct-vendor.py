#!/usr/bin/env python3
"""Reconstruct a raw vendor ext4 from Git; not a byte-identical stock backup."""
import argparse, ctypes as C, fnmatch, hashlib, json, os, pathlib, shutil, stat, struct, subprocess, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]
SIZE = 1006632960
DIRS = ("app","bin","etc","firmware","framework","lib","lib64","odm","overlay","rfs")
FILES = ("build.prop","default.prop","ueventd.rc")

def run(*args, **kw):
    return subprocess.run([str(a) for a in args], check=True, **kw)

def sha(p):
    with open(p,"rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def configs(p):
    data=p.read_bytes()
    records=[]
    i=0
    while i<len(data):
        length,mode,uid,gid,caps=struct.unpack_from("<HHHHQ",data,i)
        if length<16 or i+length>len(data): raise ValueError("Malformed fs_config: "+str(p))
        name=data[i+16:i+length].split(b"\0",1)[0].decode("ascii")
        records.append((name,mode,uid,gid,caps))
        i+=length
    return records

class Labeler:
    class Opt(C.Structure):
        _fields_=[("type",C.c_int),("value",C.c_char_p)]
    def __init__(self,p):
        self.lib=C.CDLL("libselinux.so.1",use_errno=True)
        self.lib.selabel_open.argtypes=[C.c_uint,C.POINTER(self.Opt),C.c_uint]
        self.lib.selabel_open.restype=C.c_void_p
        self.lib.selabel_lookup_raw.argtypes=[C.c_void_p,C.POINTER(C.c_char_p),C.c_char_p,C.c_int]
        self.lib.selabel_lookup_raw.restype=C.c_int
        self.lib.freecon.argtypes=[C.c_void_p]
        self.lib.selabel_close.argtypes=[C.c_void_p]
        opt=self.Opt(3,os.fsencode(p)) # SELABEL_OPT_PATH
        self.handle=self.lib.selabel_open(0,C.byref(opt),1) # SELABEL_CTX_FILE
        if not self.handle: raise OSError(C.get_errno(),"selabel_open")
    def label(self,path,mode):
        out=C.c_char_p()
        if self.lib.selabel_lookup_raw(self.handle,C.byref(out),path.encode(),mode)<0:
            raise OSError(C.get_errno(),"No SELinux context for "+path)
        try: return out.value.decode()
        finally: self.lib.freecon(out)
    def close(self): self.lib.selabel_close(self.handle)

def walk(root):
    yield root
    for d,ds,fs in os.walk(root,followlinks=False):
        ds.sort(); fs.sort()
        for n in ds+fs: yield pathlib.Path(d)/n

def metadata(path,st,records):
    # AOSP Android 11 defaults, with exact vendor overrides taking precedence.
    name="vendor"+path if path!="/" else "vendor"
    mode=stat.S_IMODE(st.st_mode)
    uid=gid=caps=0
    if stat.S_ISDIR(st.st_mode):
        mode=0o755
        if name=="vendor": gid=2000
        if name=="vendor/bin": mode,gid=0o751,2000
    elif stat.S_ISLNK(st.st_mode):
        mode=0o777
    else:
        mode=0o755 if mode&0o111 else 0o644
        if name.startswith(("vendor/bin/","vendor/xbin/")): mode,gid=0o755,2000
        if name in ("vendor/build.prop","vendor/default.prop","vendor/odm/build.prop","vendor/odm/default.prop","vendor/odm/etc/build.prop"): mode,gid=0o600,0
        if name in ("vendor/etc/fs_config_files","vendor/etc/fs_config_dirs"): mode,gid=0o444,0
        if name=="vendor/bin/install-recovery.sh": mode,gid=0o750,0
        if name=="vendor/etc/recovery.img": mode,gid=0o440,0
    matched="inferred Android 11 defaults + Git executable bits"
    for pattern,m,u,g,c in records:
        if fnmatch.fnmatchcase(name,pattern):
            mode,uid,gid,caps=m,u,g,c
            matched=pattern
            break
    # Match the original Samsung wifi.rc intent before mounting vendor read-only.
    if name=="vendor/etc/wifi/indoorchannel.info":
        if not stat.S_ISREG(st.st_mode):
            raise RuntimeError("Unexpected indoorchannel.info inode")
        uid,gid,mode=1000,1010,0o664
        matched="stock wifi.rc ownership/mode applied at image construction"
    return {"uid":uid,"gid":gid,"mode":mode,"capabilities":caps,"rule":matched}

def capbytes(c):
    return struct.pack("<IIIII",0x02000001,c&0xffffffff,0,c>>32,0)

def verify(image,manifest,source):
    # Privileged read-only mount verifies all paths, bytes, owners, modes and xattrs.
    with tempfile.TemporaryDirectory(prefix="a20s-verify-") as t:
        m=pathlib.Path(t)/"mnt"; m.mkdir()
        loop=subprocess.check_output(["losetup","--find","--show","--read-only",str(image)],text=True).strip()
        mounted=False
        try:
            run("mount","-t","ext4","-o","ro,noload,nosuid,nodev,noexec",loop,m)
            mounted=True
            expected=set(manifest)
            actual={"/"+str(p.relative_to(m)) if p!=m else "/" for p in walk(m)}
            actual.discard("/lost+found")
            if actual!=expected: raise RuntimeError("Path mismatch: "+repr(actual^expected))
            for name,meta in manifest.items():
                p=m/name.lstrip("/")
                s=p.lstat()
                if (s.st_uid,s.st_gid,stat.S_IMODE(s.st_mode))!=(meta["uid"],meta["gid"],meta["mode"]):
                    raise RuntimeError("Ownership or mode mismatch: "+name)
                label=os.getxattr(p,"security.selinux",follow_symlinks=False).rstrip(b"\0").decode()
                if label!=meta["context"]: raise RuntimeError("Label mismatch: "+name)
                if meta["capabilities"] and os.getxattr(p,"security.capability",follow_symlinks=False)!=capbytes(meta["capabilities"]):
                    raise RuntimeError("Capability mismatch: "+name)
                if "link" in meta and (not p.is_symlink() or os.readlink(p)!=meta["link"]): raise RuntimeError("Symlink mismatch: "+name)
                if "sha256" in meta and (not stat.S_ISREG(s.st_mode) or sha(p)!=meta["sha256"]): raise RuntimeError("Content mismatch: "+name)
        finally:
            if mounted: run("umount",m)
            run("losetup","-d",loop)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("output",type=pathlib.Path)
    ap.add_argument("--verify-mount",action="store_true")
    ap.add_argument("--source-tree",type=pathlib.Path,help="staged vendor root; defaults to this repository")
    a=ap.parse_args()
    out=a.output.resolve()
    source_root=(a.source_tree or ROOT).resolve()
    if not source_root.is_dir(): ap.error("Source tree is not a directory")
    if out.exists(): ap.error("Output exists")
    if a.verify_mount and os.geteuid()!=0: ap.error("Mount verification requires root")
    run("python3",ROOT/"tools/validate-source.py")
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="a20s-rebuild-",dir=out.parent) as t:
        t=pathlib.Path(t)
        source=t/"tree"; source.mkdir()
        for d in DIRS: shutil.copytree(source_root/d,source/d,symlinks=True)
        for f in FILES: shutil.copy2(source_root/f,source/f,follow_symlinks=False)
        # Git does not track empty directories. Stock fstab requires these
        # mountpoints on the read-only vendor filesystem before mount_all.
        # Derive actual vendor mount targets from the fstab, not a fixed list.
        mountpoints=set()
        for line in (source/"etc/fstab.qcom").read_text().splitlines():
            row=line.split("#",1)[0].split()
            if len(row)==5 and row[1].startswith("/vendor/"):
                name=row[1][len("/vendor/"):]
                if not name or any(part in ("", ".", "..") for part in name.split("/")):
                    raise RuntimeError("Unsafe vendor mountpoint: "+name)
                mountpoints.add(name)
        if not {"dsp","firmware_mnt","firmware-modem"} <= mountpoints:
            raise RuntimeError("Required firmware mountpoints missing from fstab")
        # The GSI bootchecker expects this optional configuration directory.
        mountpoints.add("etc/sysconfig")
        for name in sorted(mountpoints):
            target=source/name
            if target.is_symlink() or (target.exists() and not target.is_dir()):
                raise RuntimeError("Invalid firmware mountpoint: "+name)
            target.mkdir(mode=0o755, parents=True, exist_ok=True)
        image=t/"vendor.img"
        contexts=source/"etc/selinux/vendor_file_contexts"
        combined=t/"combined_file_contexts"
        # Stock vendor contexts omit platform-defined generic vendor labels.
        vendor_lines=contexts.read_text().splitlines()
        keys={tuple(line.split()[:-1]) for line in vendor_lines if line.strip() and not line.lstrip().startswith("#")}
        platform_lines=(ROOT/"tools/android11-vendor-file-contexts").read_text().splitlines()
        combined.write_text("\n".join([line for line in platform_lines if line.strip() and not line.lstrip().startswith("#") and tuple(line.split()[:-1]) not in keys]+vendor_lines)+"\n")
        labeler=Labeler(combined)
        file_rules=configs(source/"etc/fs_config_files")
        dir_rules=configs(source/"etc/fs_config_dirs")
        manifest={}
        try:
            for p in walk(source):
                name="/"+str(p.relative_to(source)) if p!=source else "/"
                if any(c.isspace() or c in '"\\' for c in name): raise ValueError("Unsupported path "+name)
                st=p.lstat()
                meta=metadata(name,st,dir_rules if stat.S_ISDIR(st.st_mode) else file_rules)
                meta["context"]=labeler.label("/vendor"+(name if name!="/" else ""),st.st_mode)
                meta["type"]=stat.S_IFMT(st.st_mode)
                if stat.S_ISLNK(st.st_mode): meta["link"]=os.readlink(p)
                elif stat.S_ISREG(st.st_mode): meta["sha256"]=sha(p)
                elif not stat.S_ISDIR(st.st_mode): raise ValueError("Unsupported inode "+name)
                manifest[name]=meta
        finally: labeler.close()
        with image.open("wb") as f: f.truncate(SIZE)
        # Explicit older-kernel-compatible feature set; no modern orphan_file or csum_seed.
        run("mke2fs","-q","-F","-t","ext4","-b","4096","-I","256","-m","0","-L","vendor","-O","none,has_journal,ext_attr,resize_inode,dir_index,filetype,extent,flex_bg,sparse_super,large_file,huge_file,uninit_bg,dir_nlink,extra_isize","-d",source,image)
        attrs=t/"attrs"; attrs.mkdir()
        commands=["rmdir /lost+found"]
        for idx,(name,meta) in enumerate(manifest.items()):
            ctx=attrs/("context-"+str(idx)); ctx.write_bytes(meta["context"].encode()+b"\0")
            commands += [f"set_inode_field {name} uid {meta['uid']}",f"set_inode_field {name} gid {meta['gid']}",f"set_inode_field {name} mode 0{(meta['type']|meta['mode']):o}",f"ea_set -f {ctx} {name} security.selinux"]
            if meta["capabilities"]:
                cp=attrs/("cap-"+str(idx)); cp.write_bytes(capbytes(meta["capabilities"]))
                commands.append(f"ea_set -f {cp} {name} security.capability")
        cmd=t/"debugfs.txt"; cmd.write_text("\n".join(commands)+"\n")
        log=t/"debugfs.log"
        with log.open("w") as f: run("debugfs","-w","-f",cmd,image,stdout=f,stderr=subprocess.STDOUT)
        # debugfs often returns success even for individual command errors.
        lines=log.read_text(errors="replace").splitlines()
        unexpected=[x for x in lines if x.strip() and not x.startswith(("debugfs:","debugfs ")) and not x.startswith("Allocated inode")]
        if unexpected: raise RuntimeError("Unexpected debugfs output: "+repr(unexpected[:20]))
        run("e2fsck","-fn",image)
        if image.stat().st_size!=SIZE: raise RuntimeError("Wrong image geometry")
        if a.verify_mount: verify(image,manifest,source)
        report={"source_commit":subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip(),"sha256":sha(image),"bytes":SIZE,"filesystem":"ext4","reconstructed":True,"original_metadata_verified":False,"mount_verified":a.verify_mount,"boot_tested":False,"avb_signed":False,"file_count":len(manifest),"metadata":manifest}
        os.link(image,out)
        out.with_name(out.name+".json").write_text(json.dumps(report,indent=2)+"\n")
        out.with_name(out.name+".sha256").write_text(report["sha256"]+"  "+out.name+"\n")
        print("Reconstructed raw ext4:",out,report["sha256"],"mount verified:",a.verify_mount)

if __name__=="__main__": main()
