#!/usr/bin/env python3
"""Check clean stock baseline and the narrowly scoped GSI bring-up edits."""
import subprocess, re, pathlib
ROOT=pathlib.Path(__file__).resolve().parents[1]
BASE="c708f666ab857d8c6ba1f1673715defa3a5fb3e8"
def git(*args):
    return subprocess.check_output(["git","-C",str(ROOT),*args])
def require(ok,msg):
    if not ok: raise RuntimeError(msg)
def read(p): return (ROOT/p).read_bytes()
def original(p): return git("show",BASE+":"+p)
p="etc/selinux/vendor_sepolicy.cil"
expected=original(p)
for alias in ("felicalock","felica","mfw","mfs","mfm","mfc"):
    for line in (f"(typealias {alias})\n", f"(typealiasactual {alias} felica_app)\n"):
        b=line.encode()
        require(expected.count(b)==1,"unexpected alias "+alias)
        expected=expected.replace(b,b"",1)
require(read(p)==expected,"unreviewed SELinux edits")
p="etc/selinux/vendor_property_contexts"
old=b"vendor.bluetooth_fw_ver   u:object_r:vendor_btfw_prop:s0"
require(original(p).count(old)==1,"unexpected Bluetooth context")
require(read(p)==original(p).replace(old,old+b" exact string",1),"unreviewed property edits")
seen=set()
for n,line in enumerate(read(p).decode().splitlines(),1):
    tok=line.split("#",1)[0].split()
    if not tok: continue
    require(len(tok)>=2 and (len(tok)==2 or tok[2] in ("exact","prefix")),f"property syntax {n}")
    key=(tok[0],tok[2] if len(tok)>2 else "prefix")
    require(key not in seen,f"duplicate property {key}")
    seen.add(key)
p="ueventd.rc"
expected=original(p).replace(b"/sys/kernel/qvr_external_sensor/fd  0660  system  system",b"/sys/kernel/qvr_external_sensor fd 0660 system system").replace(b"\n*/\n",b"\n# Removed stray C-style comment terminator\n")
firmware_line=b"firmware_directories /vendor/firmware_mnt/image/  /vendor/firmware-modem/image/"
require(expected.count(firmware_line)==1,"unexpected stock firmware search paths")
expected=expected.replace(firmware_line,b"firmware_directories /vendor/firmware/ /vendor/firmware_mnt/image/ /vendor/firmware-modem/image/",1)
expected=expected.replace(b"# LED class devices\n", b"# LED class devices\n# Android lights HAL controls panel brightness as system:system.\n/sys/class/leds/lcd-backlight brightness 0664 system system\n", 1)
require(b"/sys/class/leds/lcd-backlight brightness 0664 system system" in expected, "missing LCD backlight ownership rule")
require(read(p)==expected,"unexpected ueventd edits")
require(b"firmware_directories /vendor/firmware/" in read(p),
        "ueventd must search the packaged WLAN firmware directory")
for n,line in enumerate(read(p).decode().splitlines(),1):
    tok=line.split("#",1)[0].split()
    if not tok: continue
    if tok[0].startswith("/sys/"): require(len(tok) in (5,6),f"sysfs syntax {n}")
    require(tok[0]!="*/",f"stray comment {n}")
p="etc/selinux/vendor_file_contexts"
# APEX device-mapper read-ahead must retain the platform label.
old=b"/sys/devices/virtual/block/dm-[0-9]+/queue/read_ahead_kb u:object_r:sysfs_mmc_host:s0\n"
expected=original(p)
require(expected.count(old)==1,"unexpected stock dm read-ahead rule")
require(read(p)==expected.replace(old,b"",1),"unreviewed vendor file context edits")
removed={"etc/selinux/"+n for n in ("precompiled_sepolicy","precompiled_sepolicy.plat_sepolicy_and_mapping.sha256","precompiled_sepolicy.product_sepolicy_and_mapping.sha256","precompiled_sepolicy.system_ext_sepolicy_and_mapping.sha256")}
for p in removed: require(not (ROOT/p).exists(),"stale policy cache "+p)
allowed=removed|{"build.prop","bin/boringssl_self_test32","etc/init/boringssl_self_test.rc","etc/init/emservice.rc","etc/init/init.vendor.rilchip.rc","etc/selinux/vendor_file_contexts","etc/selinux/vendor_sepolicy.cil","etc/selinux/vendor_property_contexts","ueventd.rc","etc/fstab.qcom","etc/init/hw/init.qcom.rc","etc/init/hw/init.target.rc","etc/init/wifi.rc","etc/init/wifi_netfix.rc","etc/init/android.hardware.gatekeeper@1.0-service-qti.rc","lib/modules/wlan.ko","lib/modules/pronto_wlan.ko","etc/wifi/WCNSS_qcom_cfg.ini","firmware/wlan/prima/WCNSS_qcom_cfg.ini","docs/64bit-only-migration.md","docs/arm64-only-migration-blockers.md"}
changed=set(git("diff","--name-only",BASE).decode().splitlines())
changed_payload={p for p in changed if not p.startswith((".github/","tools/","android17/")) and p!="README.md"}
# A manual kernel-release import replaces this binary at workflow runtime; a
# normal source push intentionally keeps the donor blob untouched.
optional={"lib/modules/pronto_wlan.ko"}
require(changed_payload==allowed or changed_payload==allowed-optional,"unexpected vendor payload changes")
p="bin/boringssl_self_test32"
require(not (ROOT/p).exists(),"32-bit BoringSSL test must be removed from the 64-bit-only vendor")
p="bin/boringssl_self_test64"
require(read(p)==original(p) and (ROOT/p).stat().st_mode & 0o111,
        "64-bit BoringSSL test changed or lost its executable bit")
p="etc/init/boringssl_self_test.rc"
expected_rc=b"""# Run the BoringSSL self-test for the supported AArch64 ABI.
on early-init && property:ro.product.cpu.abilist64=*
    exec_start boringssl_self_test64_vendor

service boringssl_self_test64_vendor /vendor/bin/boringssl_self_test64
    setenv BORINGSSL_SELF_TEST_CREATE_FLAG true # Any nonempty value counts as true
    stdio_to_kmsg
"""
require(read(p)==expected_rc,"BoringSSL init must start only the 64-bit self-test")

# Self-tests must report failure without forcing a device reboot. Audit every
# vendor init rc file, rather than only the BoringSSL file, so future self-test
# services cannot silently reintroduce a reboot-on-failure action.
for rc_path in sorted((ROOT/"etc/init").rglob("*.rc")):
    relative = rc_path.relative_to(ROOT)
    source = read(str(relative)).decode(errors="replace")
    if re.search(r"self.?test|boringssl", str(relative), re.IGNORECASE) or re.search(
        r"self.?test|boringssl", source, re.IGNORECASE
    ):
        require("reboot" not in source.lower(),
                f"self-test init file must not contain reboot behavior: {relative}")
p="build.prop"
expected=original(p)
for line in ["ro.config.media_sound=Media_preview_Touch_the_light.ogg\n","ro.config.ringtone_2=Atomic_Bell.ogg\n","ro.config.notification_sound_2=Signal.ogg\n","ro.config.pageboost.vramdisk.bootfile.enabled=true\n","ro.config.pageboost.io_prefetch.enabled=true\n","ro.config.pageboost.io_prefetch.level=3\n","ro.config.pageboost.active_launch.enabled=true\n","ro.config.pageboost.vramdisk.without_predict=true\n","vendor.hw.fm.init=0\n"]:
    b=line.encode()
    require(expected.count(b)==1,"unexpected stock legacy property: "+line)
    expected=expected.replace(b,b"",1)
abi_hybrid=b"ro.vendor.product.cpu.abilist=arm64-v8a,armeabi-v7a,armeabi\nro.vendor.product.cpu.abilist32=armeabi-v7a,armeabi\nro.vendor.product.cpu.abilist64=arm64-v8a\n"
require(expected.count(abi_hybrid)==1,"unexpected vendor ABI baseline")
expected=expected.replace(b"persist.vendor.radio.enableadvancedscan=false\n",
                          b"persist.vendor.radio.enableadvancedscan=false\nvendor.display.lcd_density=280\n",1)
require(read(p)==expected,"unreviewed build.prop changes")
p="etc/init/emservice.rc"
old=b"on property:init.svc.ril-daemon=restarting\n    start emservicerild\n\n"
new=b""
require(original(p).count(old)==1 and read(p)==original(p).replace(old,new,1),"unreviewed radio service edit")
p="etc/init/init.vendor.rilchip.rc"
old=b"    socket sap_uim_socket1 stream 660 bluetooth bluetooth\n"
new=b"    socket sap_uim_socket1 stream 660 bluetooth bluetooth\n    onrestart start emservicerild\n"
require(original(p).count(old)==1 and read(p)==original(p).replace(old,new,1),"unreviewed radio service edit")
p="etc/fstab.qcom"
old=original(p)
require(old.count(b",fileencryption=ice,")==1,"unexpected stock encryption flag")
require(read(p)==old.replace(b",fileencryption=ice,",b",",1),"unexpected fstab change")
rows=[l.split() for l in read(p).decode().splitlines() if l.strip() and not l.lstrip().startswith("#")]
require(all(len(row)==5 for row in rows),"invalid fstab column count")
data=[row for row in rows if row[1]=="/data"]
require(len(data)==1,"unexpected data entries")
require(not any(x.split("=")[0] in ("fileencryption","forceencrypt","forcefdeorfbe","encryptable","metadata_encryption","keydirectory") for x in data[0][4].split(",")),"encryption flag remains")
p="etc/init/hw/init.qcom.rc"
old="    exec u:r:vendor_modprobe:s0 -- /vendor/bin/modprobe -a -d /vendor/lib/modules msm_11ad_proxy".encode()
new="    # SM-A207M vendor contains no msm_11ad_proxy module or alias; omit stale optional WiGig load.".encode()
expected=original(p)
require(expected.count(old)==1,"unexpected optional module init change")
expected=expected.replace(old,new,1)
old=b"    insmod /system/lib/modules/pronto/pronto_wlan.ko con_mode=5\n"
new=b"    insmod /vendor/lib/modules/pronto_wlan.ko con_mode=5\n"
require(expected.count(old)==1,"unexpected Wi-Fi module load path")
expected=expected.replace(old,new,1)
old=b"import /vendor/etc/init/hw/init.qcom.test.rc\n"
new=b"# Optional Qualcomm factory-test import omitted: no init.qcom.test.rc in this vendor.\n"
require(expected.count(old)==1,"unexpected test import")
require(not (ROOT/"etc/init/hw/init.qcom.test.rc").exists(),"optional test init now exists; review import")
expected=expected.replace(old,new,1)
old=b"    interface android.hardware.wifi.supplicant@1.3::ISupplicant default\n"
require(read(p).count(old)==1,"unexpected supplicant 1.3 service registration")
anchor=b"    interface android.hardware.wifi.supplicant@1.1::ISupplicant default\n"
require(expected.count(anchor)==1,"missing supplicant 1.1 service registration")
expected=expected.replace(anchor,anchor+old,1)
duplicate_time_daemon=b"""service time_daemon /vendor/bin/time_daemon
    class main
    user system
    group system
    capabilities SYS_TIME

"""
require(expected.count(duplicate_time_daemon)==1,"unexpected qcom time_daemon declaration")
expected=expected.replace(duplicate_time_daemon,b"# time_daemon is defined in the dedicated etc/init/init.time_daemon.rc.\\n\\n",1)
require(read(p)==expected,"unexpected qcom init changes")
require((ROOT/"lib/modules/wlan.ko").is_symlink() and
        (ROOT/"lib/modules/wlan.ko").readlink()==pathlib.Path("/vendor/lib/modules/pronto_wlan.ko"),
        "Wi-Fi module link must resolve to the vendor module")
require(not (ROOT/"lib/modules/msm_11ad_proxy.ko").exists(),"WiGig module now exists; review init")
require(b"msm_11ad_proxy" not in read("lib/modules/modules.alias") and b"msm_11ad_proxy" not in read("lib/modules/modules.dep"),"WiGig module metadata changed")
for line in read("lib/modules/modules.dep").decode().splitlines():
    for entry in line.replace(":"," ").split():
        require(entry.startswith("/vendor/lib/modules/") and (ROOT/entry[len("/vendor/"):]).is_file(),"missing module dependency "+entry)
p="etc/init/hw/init.target.rc"
expected=original(p)
carrier_import=b"import init.carrier.rc\n"
require(expected.count(carrier_import)==1,"unexpected stock carrier init import")
expected=expected.replace(carrier_import,b"# Optional carrier-specific init fragment is not included in this vendor payload.\n",1)
for command in ["    mkdir /firmware 0771 system system","    mkdir /system 0777 root root","    mkdir /bt_firmware 0771 system system","    mkdir /dsp 0771 media media"]:
    line=(command+"\n").encode()
    require(expected.count(line)==1,"unexpected legacy root mkdir "+command)
    expected=expected.replace(line,b"",1)
stale_thermal_time=b"""service thermal-engine /system/vendor/bin/thermal-engine
   class main
   user root
   socket thermal-send-client stream 0666 system system
   socket thermal-recv-client stream 0660 system system
   socket thermal-recv-passive-client stream 0666 system system
   socket thermal-send-rule stream 0660 system system
   group root

service time_daemon /system/vendor/bin/time_daemon
   class late_start
   user root
   group root

"""
require(expected.count(stale_thermal_time)==1,"unexpected stale target thermal/time services")
expected=expected.replace(stale_thermal_time,b"# thermal-engine and time_daemon use their dedicated /vendor/bin service definitions.\\n\\n",1)
old=b"import /vendor/etc/init/hw/init.${ro.product.device}.rc\nimport /vendor/etc/init/hw/init.${ro.product.name}.rc\n"
new=b"# GSI product identity is not the vendor hardware identity.\n# The stock init.a20s.rc only starts Samsung system-side sswap/pageboostd;\n# neither is supplied by this vendor. Leave these optional imports out of GSI bring-up.\n"
require(expected.count(old)==1,"unexpected product imports")
require(read(p)==expected.replace(old,new,1),"unexpected target init changes")
for line in read(p).decode().splitlines():
    if "modprobe -a -d /vendor/lib/modules " in line and not line.lstrip().startswith("#"):
        for module in line.split("modprobe -a -d /vendor/lib/modules ",1)[1].split():
            require((ROOT/"lib/modules"/(module+".ko")).is_file(),"missing required audio module "+module)
p="etc/init/wifi.rc"
expected=original(p)
for command in ["    chown system wifi /vendor/etc/wifi/indoorchannel.info","    chmod 0664 /vendor/etc/wifi/indoorchannel.info"]:
    line=(command+"\n").encode()
    require(expected.count(line)==1,"unexpected Wi-Fi metadata action")
    expected=expected.replace(line,b"",1)
require(read(p)==expected,"unexpected Wi-Fi init changes")
require(read("etc/wifi/indoorchannel.info")==original("etc/wifi/indoorchannel.info"),"Wi-Fi regulatory configuration altered")

# The WLAN module and its daemons must be present before their init services run.
wifi_init = read("etc/init/wifi_netfix.rc").decode()
wifi_module = "exec u:r:vendor_modprobe:s0 -- /vendor/bin/modprobe -a -d /vendor/lib/modules pronto_wlan"
require("on early-boot\n" in wifi_init and "on boot\n" not in wifi_init,
        "Pronto must load after vendor mounts and before class main starts")
require(wifi_module in wifi_init and wifi_init.index(wifi_module) < wifi_init.index("service wcnss-service"),
        "Wi-Fi module load must precede the WCNSS service definition")
for node in ("/sys/module/wlan", "/dev/wcnss_wlan", "/dev/wcnss_ctrl"):
    wait_line = f"wait {node} 5"
    require(wait_line in wifi_init and wifi_init.index(wait_line) > wifi_init.index(wifi_module)
            and wifi_init.index(wait_line) < wifi_init.index("service wcnss-service"),
            "Wi-Fi init must wait for " + node + " after module insertion")
require((ROOT/"lib/modules/pronto_wlan.ko").is_file(),
        "missing vendor Pronto WLAN module")
for firmware in ("WCNSS_cfg.dat", "WCNSS_qcom_cfg.ini",
                 "WCNSS_qcom_wlan_nv.bin", "WCNSS_wlan_dictionary.dat"):
    require((ROOT/"firmware/wlan/prima"/firmware).is_file(),
            "missing packaged WLAN firmware "+firmware)
expected_wlan_vermagic = b"vermagic=4.9.227-perf-22853213 SMP preempt mod_unload modversions aarch64"
require(expected_wlan_vermagic in read("lib/modules/pronto_wlan.ko"),
        "Pronto WLAN module vermagic does not match the A20s kernel build")
require(b"pronto_wlan.ko" in read("lib/modules/modules.load") and
        b"/vendor/lib/modules/pronto_wlan.ko:" in read("lib/modules/modules.dep"),
        "Pronto module metadata must match the vendor module path")
require((ROOT/"bin/wcnss_service").is_file() and (ROOT/"bin/cnss-daemon").is_file(),
        "missing A20s WCNSS/CNSS daemon binary")
require("service wcnss-service /vendor/bin/wcnss_service" in wifi_init and
        "service cnss-daemon /vendor/bin/cnss-daemon -n -l" in wifi_init and
        wifi_init.count("    override") == 2,
        "Wi-Fi services must use real vendor paths and override stale stock definitions")

# Gatekeeper must be started after QSEE has registered its secure listeners.
gatekeeper_rc = b"""# QSEECom publishes this property only after its secure listener services
# have registered. Gatekeeper must start for every device with this HAL; do
# not make its availability depend on the optional StrongBox-version property.
on property:vendor.sys.listeners.registered=true
    enable gatekeeper-1-0
    start gatekeeper-1-0

service gatekeeper-1-0 /vendor/bin/hw/android.hardware.gatekeeper@1.0-service-qti
    class early_hal
    user system
    group system
    disabled
"""
require(read("etc/init/android.hardware.gatekeeper@1.0-service-qti.rc") == gatekeeper_rc,
        "unexpected Gatekeeper init rule")
require(b"vendor.sys.listeners.registered   u:object_r:vendor_tee_listener_prop:s0" in read("etc/selinux/vendor_property_contexts"),
        "missing QSEE listener property context")
require(b"(allow tee_30_0 vendor_tee_listener_prop (property_service (set)))" in read("etc/selinux/vendor_sepolicy.cil"),
        "TEE cannot publish the QSEE listener readiness property")
print(f"Verified {len(seen)} property rules, six alias pairs, ueventd syntax, stock payload delta, BoringSSL and fstab.")
