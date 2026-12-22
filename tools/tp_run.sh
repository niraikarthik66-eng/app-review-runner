#!/usr/bin/env bash
# Inside the emulator job. $1 = app letter
set -u
APP=$1; OUT=$PWD/out/$APP; mkdir -p "$OUT"
adb wait-for-device
adb shell getprop ro.product.cpu.abilist > "$OUT/device.txt"; adb shell getprop ro.build.version.sdk >> "$OUT/device.txt"
adb install-multiple -r -g apps/$APP/*.apk >"$OUT/install.txt" 2>&1 || { echo "install failed"; exit 1; }
PKG=$(cat "apps/$APP.pkg")
# only permissions the manifest asks for take effect
adb shell appops set "$PKG" SYSTEM_ALERT_WINDOW allow >/dev/null 2>&1
if [ -d files ]; then
  for f in files/*; do adb push "$f" /sdcard/Download/ >/dev/null 2>&1
    adb shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d "file:///sdcard/Download/$(basename "$f")" >/dev/null 2>&1; done
fi
adb logcat -c >/dev/null 2>&1
python3 tools/tp_drive.py "$PKG" "plan/$APP.txt" "$OUT"
