#!/usr/bin/env python3
import json, re, subprocess, xml.etree.ElementTree as ET
from pathlib import Path
root = Path(__file__).resolve().parents[1]
manifest = json.loads((root / "tools/patch-manifest.json").read_text())
def git(*args):
    return subprocess.check_output(["git", "-C", str(root), *args])
def require(condition, message):
    if not condition:
        raise RuntimeError(message)
for entry in manifest["files"]:
    p = root / entry["path"]
    require(git("rev-parse", manifest["base"] + ":" + entry["path"]).decode().strip() == entry["oldBlob"], "wrong base blob")
    if entry.get("delete"):
        require(not p.exists(), str(p) + " still exists")
    else:
        require(p.is_file() and not p.is_symlink(), str(p))
        if p.suffix == ".xml":
            ET.parse(p)
        if p.suffix == ".sh":
            subprocess.run(["bash", "-n", str(p)], check=True)
for p in sorted((root / "etc").rglob("*media_codecs*.xml")):
    doc = ET.parse(p)
    names = [n.get("name") for n in doc.iter("MediaCodec")]
    require("OMX.qcom.video.decoder.vp9" not in names, str(p) + ": nonsecure VP9 remains")
    old = ET.fromstring(git("show", manifest["base"] + ":" + str(p.relative_to(root))))
    require(sum(n.get("name") == "OMX.qcom.video.decoder.vp9.secure" for n in old.iter("MediaCodec")) == names.count("OMX.qcom.video.decoder.vp9.secure"), str(p) + ": secure decoder changed")
for name in ["audio_policy_configuration.xml", "audio_policy_configuration_sec.xml"]:
    doc = ET.parse(root / "etc" / name)
    for module in doc.iter("module"):
        ports = {n.get("name"): n.get("role") for n in module.iter("mixPort")}
        ports.update({n.get("tagName"): n.get("role") for n in module.iter("devicePort")})
        for n in module.iter("mixPort"):
            flags = n.get("flags", "").split("|")
            require(not ("AUDIO_OUTPUT_FLAG_PRIMARY" in flags and "AUDIO_OUTPUT_FLAG_DEEP_BUFFER" in flags), name)
        for route in module.iter("route"):
            require(ports.get(route.get("sink")) == "sink", "Invalid sink: " + str(route.attrib))
            require(all(ports.get(s.strip()) == "source" for s in route.get("sources", "").split(",")), "Invalid source: " + str(route.attrib))
    if name.endswith("_sec.xml"):
        require("compressed_offload" not in (root / "etc" / name).read_text(), "offload remains")
for directory in [root / "etc/init", root / "odm"]:
    if directory.exists():
        for p in directory.rglob("*.rc"):
            for line in p.read_text(errors="replace").splitlines():
                if not line.lstrip().startswith("#"):
                    require(not re.search(r"\b(?:start|stop|restart|service|import)\b.*vaultkeeper", line, re.I), str(p) + ": " + line)
require(b"ro.vendor.build.security_patch=2023-05-01" in (root / "build.prop").read_bytes(), "vendor patch date altered")
print("Source XML, audio routes, secure VP9 counts, init references, shell syntax and patch date verified")
