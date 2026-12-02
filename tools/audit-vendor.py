#!/usr/bin/env python3
"""Read-only audit of the full checked-out vendor payload; runtime compatibility is not inferred."""
import collections, json, pathlib, re, shlex, subprocess, sys, xml.etree.ElementTree as ET
ROOT=pathlib.Path(__file__).resolve().parents[1]
PAYLOAD=("app","bin","etc","firmware","framework","lib","lib64","odm","overlay","rfs")
def local(path):
    if path.startswith("/system/vendor/"):
        path=path[len("/system"):]
    if path.startswith("/vendor/"):
        return ROOT/path[len("/vendor/"):]
    if path.startswith("/odm/"):
        return ROOT/"odm"/path[len("/odm/"):]
    return None
def exists(p):
    return p is not None and (p.exists() or p.is_symlink())
report={"source_commit":subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip(),
        "boot_tested":False,"scope":"static vendor payload audit",
        "missing_service_executables":[],"missing_imports":[],"dynamic_imports":[],
        "duplicate_service_names":[],"xml_parse_errors":[],"module_alias_targets_missing":[],
        "symlinks_external_or_unresolved":[],"encryption_commands":[]}
services=collections.defaultdict(list)
rc=sorted(p for d in PAYLOAD for p in (ROOT/d).rglob("*.rc") if p.is_file())
for p in rc:
    for n,line in enumerate(p.read_text(errors="replace").splitlines(),1):
        s=line.strip()
        if not s or s.startswith("#"): continue
        try: t=shlex.split(s,comments=True)
        except ValueError: continue
        if not t: continue
        where=f"{p.relative_to(ROOT)}:{n}"
        if t[0]=="service" and len(t)>=3:
            services[t[1]].append(where)
            dest=local(t[2])
            if dest is not None and "$" not in t[2] and not exists(dest):
                report["missing_service_executables"].append({"location":where,"path":t[2]})
        if t[0]=="import" and len(t)>=2:
            if "$" in t[1]: report["dynamic_imports"].append({"location":where,"path":t[1]})
            else:
                dest=local(t[1])
                if dest is None and not t[1].startswith("/"): dest=p.parent/t[1]
                if dest is not None and not exists(dest):
                    report["missing_imports"].append({"location":where,"path":t[1]})
        if re.search(r"\benablefilecrypto\b|\bfileencryption=|\bforceencrypt=",s):
            report["encryption_commands"].append({"location":where,"command":s})
report["duplicate_service_names"]=[{"name":k,"locations":v} for k,v in sorted(services.items()) if len(v)>1]
xml=sorted(p for d in PAYLOAD for p in (ROOT/d).rglob("*.xml") if p.is_file() and not p.is_symlink())
for p in xml:
    try: ET.parse(p)
    except (ET.ParseError, OSError) as e: report["xml_parse_errors"].append({"path":str(p.relative_to(ROOT)),"error":str(e)})
modules=sorted((ROOT/"lib/modules").glob("*.ko"))
module_names={p.stem.replace("-","_") for p in modules}
# Record embedded module ABI expectations without modifying or force-loading modules.
magic=collections.defaultdict(list)
for p in modules:
    if p.is_symlink():
        magic["(symlink: "+str(p.readlink())+")"].append(p.name)
        continue
    m=re.search(rb"vermagic=([^\\x00]+)\\x00",p.read_bytes())
    magic[m.group(1).decode("ascii","replace") if m else "(missing vermagic)"].append(p.name)
report["module_vermagic"]=[{"vermagic":k,"modules":v} for k,v in sorted(magic.items())]
for line in (ROOT/"lib/modules/modules.alias").read_text().splitlines():
    t=line.split()
    if len(t)==3 and t[0]=="alias" and t[2].replace("-","_") not in module_names:
        report["module_alias_targets_missing"].append(t[2])
for d in PAYLOAD:
    for p in (ROOT/d).rglob("*"):
        if not p.is_symlink(): continue
        target=str(p.readlink())
        dest=local(target) if target.startswith("/") else p.parent/target
        if not exists(dest):
            report["symlinks_external_or_unresolved"].append({"path":str(p.relative_to(ROOT)),"target":target})
report["counts"]={"init_rc":len(rc),"service_names":len(services),"xml":len(xml),"kernel_modules":len(modules),
                  "tracked_paths":len(subprocess.check_output(["git","-C",str(ROOT),"ls-files","-z"]).split(b"\0"))-1}
# Optional imports, external symlinks, duplicate conditional services and proprietary
# config XML can be legitimate. Record them rather than deleting hardware services.
out=pathlib.Path(sys.argv[1]);out.parent.mkdir(parents=True,exist_ok=True)
out.write_text(json.dumps(report,indent=2)+"\n")
print(json.dumps(report["counts"],sort_keys=True))
for k,v in report.items():
    if isinstance(v,list): print(k,len(v))
