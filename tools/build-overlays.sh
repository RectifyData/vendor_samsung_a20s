#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
ROOT="$PWD"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
git clone --quiet https://github.com/phhusson/vendor_hardware_overlay "$WORK/upstream"
git -C "$WORK/upstream" checkout --quiet 51a175d0f5ad6dbb9817b43c752e001563b27bb9
SDK="$(dirname "$(command -v apksigner)")"
AAPT="$(command -v aapt || true)"
test -n "$AAPT" || AAPT="$SDK/aapt"
UP="$WORK/upstream"
for variant in A20s A20s-SystemUI; do
    name="$(sed -nE 's/LOCAL_PACKAGE_NAME.*:=[[:space:]]*(.*)/\1/p' "$UP/Samsung/$variant/Android.mk")"
    "$AAPT" package -f -F "$WORK/$name-unsigned.apk" -M "$UP/Samsung/$variant/AndroidManifest.xml" -S "$UP/Samsung/$variant/res" -I "$UP/build/android.jar"
    apksigner sign --min-sdk-version 28 --key "$UP/build/keys/platform.pk8" --cert "$UP/build/keys/platform.x509.pem" --out "$WORK/$name.apk" "$WORK/$name-unsigned.apk"
    install -m 0644 "$WORK/$name.apk" "$ROOT/overlay/$name.apk"
done
openssl x509 -in "$UP/build/keys/platform.x509.pem" -outform DER | sha256sum | cut -d' ' -f1 > tools/overlay-cert.sha256
bash tools/verify-overlays.sh
