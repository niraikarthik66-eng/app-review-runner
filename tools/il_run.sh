#!/usr/bin/env bash
# Runs inside the emulator: installs InnerLift and plays every flow.
set -u
OUT=$PWD/out; mkdir -p "$OUT"
adb wait-for-device
adb root >/dev/null 2>&1; sleep 4; adb wait-for-device
# The emulator's launcher can freeze and put an "isn't responding" dialog
# over every app. Hide those dialogs and turn the launcher off.
until [ "$(adb shell getprop sys.boot_completed | tr -d '\r')" = 1 ]; do sleep 5; done
sleep 30
adb shell settings put global hide_error_dialogs 1 >/dev/null 2>&1
adb shell pm disable-user --user 0 com.google.android.apps.nexuslauncher >/dev/null 2>&1
adb shell am broadcast -a android.intent.action.CLOSE_SYSTEM_DIALOGS >/dev/null 2>&1
sleep 5
adb install -r -g apps/A.apk >/dev/null 2>&1 || { echo "install failed"; exit 1; }
echo "installed"
adb shell settings put system screen_off_timeout 1800000
adb shell svc power stayon true
export MAESTRO_CLI_NO_ANALYTICS=1
ROOT=$PWD
for f in flows/A/*.yaml; do
  n=$(basename "$f" .yaml)
  adb shell am broadcast -a android.intent.action.CLOSE_SYSTEM_DIALOGS >/dev/null 2>&1
  ( cd "$OUT" && timeout 900 maestro test --format junit --output "$OUT/$n.xml" --test-output-dir "$OUT/maestro-$n" "$ROOT/$f" >"$OUT/$n.log" 2>&1 ) && echo "$n pass" >> "$OUT/summary.txt" || echo "$n fail" >> "$OUT/summary.txt"
  adb exec-out uiautomator dump /dev/tty > "$OUT/$n-last.xml" 2>/dev/null
  adb exec-out screencap -p > "$OUT/$n-last.png" 2>/dev/null
done
adb logcat -d > "$OUT/logcat.txt" 2>/dev/null
# Only counts go to the public log; names stay in the sealed results.
echo "pass=$(grep -c ' pass$' "$OUT/summary.txt") fail=$(grep -c ' fail$' "$OUT/summary.txt")"
echo "files=$(find "$OUT" -type f | wc -l)"
