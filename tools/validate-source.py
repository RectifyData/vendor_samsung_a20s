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

# Donor-derived caps: only existing nonsecure codecs, no changes to secure paths.
donor_plan = json.loads((root / "tools/a02q-adaptation.json").read_text())
for filename in ("media_codecs_8953.xml", "media_codecs_vendor.xml"):
    p = root / "etc" / filename
    old = ET.fromstring(git("show", donor_plan["previous_source"] + ":etc/" + filename))
    new = ET.parse(p).getroot()
    old_codecs = list(old.iter("MediaCodec"))
    new_codecs = list(new.iter("MediaCodec"))
    require([n.attrib for n in old_codecs] == [n.attrib for n in new_codecs], filename + ": codec identity changed")
    for prev, node in zip(old_codecs, new_codecs):
        name = node.get("name")
        if name not in donor_plan["limits"]:
            require(ET.tostring(prev) == ET.tostring(node), filename + ": unrelated codec changed " + name)
            continue
        limits = {n.get("name"):n.attrib for n in node.findall("Limit")}
        caps = donor_plan["limits"][name]
        require(limits["size"]["max"] == caps["size"], filename + ": wrong size " + name)
        require(int(limits["blocks-per-second"]["max"]) == caps["blocks"], filename + ": wrong block cap " + name)
        require(limits["bitrate"]["range"] == "1-" + str(caps["bitrate"]), filename + ": wrong bitrate " + name)
        require("performance-point-3840x2160" not in limits, filename + ": stale 4K claim")
        require(int(limits["performance-point-1920x1088"]["value"]) == caps["fps"], filename + ": wrong performance point")
p = root / "etc/media_codecs_performance_8953.xml"
for node in ET.parse(p).iter("MediaCodec"):
    if node.get("name") in donor_plan["limits"]:
        require(not any(n.get("name") == "measured-frame-rate-3840x2160" for n in node.findall("Limit")), "stale 4K measurement")
print("A02q donor-derived limits verified; unrelated and secure codecs unchanged")
