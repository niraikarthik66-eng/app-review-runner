#!/usr/bin/env bash
# Runs inside the emulator job. $1 = mode (crawl|flows), $2 = app letter
set -u
MODE=$1; APP=$2; OUT=$PWD/out/$APP; mkdir -p "$OUT/video"
adb wait-for-device
[ "$MODE" = flows ] && { adb root >/dev/null 2>&1; sleep 4; adb wait-for-device; }
if [ -d "apps/$APP" ]; then
  adb install-multiple -r -g apps/$APP/*.apk >/dev/null 2>&1 \
    || adb install-multiple -r -g $(ls apps/$APP/*.apk | grep -v arm64) >/dev/null 2>&1 \
    || { echo "install failed"; adb install-multiple -r -g apps/$APP/*.apk 2>&1 | tail -2 | sed 's/[a-z]*\.[a-z]*\.[a-z.]*/pkg/g'; exit 1; }
else
  adb install -r -g "apps/$APP.apk" >/dev/null 2>&1 || { echo "install failed"; exit 1; }
fi
echo "installed"
PKG=$(cat "apps/$APP.pkg")
adb shell settings put system screen_off_timeout 1800000
adb shell svc power stayon true
( i=0; while [ ! -f /tmp/stoprec ]; do i=$((i+1)); adb shell screenrecord --bit-rate 2000000 --time-limit 170 /sdcard/v$(printf %03d $i).mp4 >/dev/null 2>&1; done ) &
REC=$!
if [ "$MODE" = crawl ]; then
  python3 tools/crawl.py "$PKG" "$OUT/screens" "${BUDGET:-2400}"
else
  export MAESTRO_CLI_NO_ANALYTICS=1
  ROOT=$PWD
  adb shell settings put global auto_time 0 >/dev/null 2>&1
  for f in flows/$APP/*.yaml; do
    [ -f "$f" ] || continue
    n=$(basename "$f" .yaml)
    case "$n" in *nextday*)
      adb shell "date $(date -u -d '+1 day' +%m%d%H%M%Y.%S)" >/dev/null 2>&1
      echo "clock moved: $(adb shell date +%F | tr -d '\r')";;
    esac
    ( cd "$OUT" && timeout 1800 maestro test --format junit --output "$OUT/$n.xml" --test-output-dir "$OUT/maestro-$n" "$ROOT/$f" >"$OUT/$n.log" 2>&1 ) && echo "$n pass" || echo "$n fail"
    adb exec-out uiautomator dump /dev/tty > "$OUT/$n-last.xml" 2>/dev/null
    adb exec-out screencap -p > "$OUT/$n-last.png" 2>/dev/null
  done
  if [ "${BUDGET:-0}" -gt 0 ] 2>/dev/null; then
    python3 tools/crawl.py "$PKG" "$OUT/screens" "$BUDGET"
  fi
fi
touch /tmp/stoprec; sleep 3; adb shell pkill -INT screenrecord >/dev/null 2>&1; sleep 4; kill $REC 2>/dev/null
for v in $(adb shell ls /sdcard/ | tr -d '\r' | grep -E '^v[0-9]+\.mp4$'); do adb pull "/sdcard/$v" "$OUT/video/" >/dev/null 2>&1; done
adb logcat -d > "$OUT/logcat.txt" 2>/dev/null
echo "files=$(find "$OUT" -type f | wc -l)"
