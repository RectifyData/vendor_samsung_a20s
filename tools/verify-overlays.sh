#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
expected="$(cat tools/overlay-cert.sha256)"
[[ "$expected" =~ ^[a-f0-9]{64}$ ]]
for variant in a20s a20s-systemui; do
    apk="overlay/treble-overlay-samsung-$variant.apk"
    cert="$(apksigner verify --min-sdk-version 28 --print-certs "$apk" | tee /dev/stderr | sed -n 's/^Signer #1 certificate SHA-256 digest: //p')"
    [[ "$cert" == "$expected" ]]
    package=me.phh.treble.overlay.samsung.a20s
    target=android
    if [[ "$variant" == a20s-systemui ]]; then
        package=me.phh.treble.overlay.samsung.a20s.systemui
        target=com.android.systemui
    fi
    aapt dump badging "$apk" | grep -F "package: name='$package'"
    xml="$(aapt dump xmltree "$apk" AndroidManifest.xml)"
    grep -F 'targetPackage' <<<"$xml" | grep -F "\"$target\""
    grep -F 'requiredSystemPropertyName' <<<"$xml" | grep -F '"ro.vendor.build.fingerprint"'
    grep -F 'requiredSystemPropertyValue' <<<"$xml" | grep -F '"+*samsung/a20s*"'
done
sha256sum overlay/treble-overlay-samsung-a20s*.apk
