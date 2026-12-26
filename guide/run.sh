#!/bin/bash
# Runs the commands of the guide and saves what came out. $1 = label
set -uo pipefail
mkdir -p out; L=$1
log(){ echo "$@" | tee -a "out/$L.txt"; }
open(){ adb shell am force-stop com.norynta.demo.$1; adb shell pm clear com.norynta.demo.$1 > /dev/null; adb shell am start -W -n com.norynta.demo.$1/demo.Main > /dev/null; sleep 6; }
snap(){ adb exec-out screencap -p > "out/$L-$1.png"; log "$1: $(file -b "out/$L-$1.png")"; }
bars(){ adb shell dumpsys activity activities | grep -m1 -o 'areBoundsLetterboxed=[a-z]*' ; adb shell dumpsys activity activities | grep -m1 -o 'letterboxReason=[A-Z_]*'; }
field(){ adb shell uiautomator dump /sdcard/u.xml > /dev/null; adb exec-out cat /sdcard/u.xml | grep -o '<node[^>]*EditText[^>]*' | grep -o ' text="[^"]*"'; }
adb shell settings put secure immersive_mode_confirmations confirmed
for a in locked34 locked36 open36 noid36; do adb install -r -g $a.apk; done
if [ "$L" = resize ]; then
  for a in locked34 locked36 open36; do
    for s in 2160x2160 2208x1656 1080x1728; do
      [ $s = 1080x1728 ] && ig=false || ig=true
      adb shell wm set-ignore-orientation-request $ig; adb shell wm size $s; adb shell wm density 420; sleep 3
      open $a; snap $a-$s; log "$(bars)"
    done
  done
  for a in open36 noid36; do
    adb shell wm set-ignore-orientation-request false; adb shell wm size 1080x1728; adb shell wm density 420; sleep 3; open $a
    XY=$(adb exec-out sh -c 'uiautomator dump /sdcard/u.xml >/dev/null; cat /sdcard/u.xml' | grep -o '<node[^>]*EditText[^>]*' | grep -o '\[[0-9,]*\]' | head -1 | tr -d '[]' | tr , ' ')
    set -- $XY; adb shell input tap $(( $1 + 60 )) $(( $2 + 40 )); sleep 1; adb shell input text bring%swater; sleep 1
    log "$a before: $(field)"
    adb shell wm size 2208x1656; sleep 4; log "$a unfolded: $(field)"
    adb shell wm size 1080x1728; sleep 4; log "$a folded again: $(field)"
  done
  # the way that is safe in every Windows shell
  adb shell screencap -p /sdcard/shot.png; adb pull /sdcard/shot.png out/resize-pull.png; log "pull: $(file -b out/resize-pull.png)"
else
  log "$(adb shell wm size)"; log "$(adb shell wm density)"; log "states: $(adb shell cmd device_state print-states | tr '\n' ' ')"; log "state: $(adb shell cmd device_state state | tr '\n' ' ')"
  for a in locked34 open36; do
    open $a; snap $a-start; log "$(bars)"
    log "fold: $(adb emu fold)"; sleep 6; adb shell input keyevent KEYCODE_WAKEUP; adb shell wm dismiss-keyguard; sleep 2; open $a; snap $a-folded; log "$(adb shell wm size)"
    log "unfold: $(adb emu unfold)"; sleep 6; open $a; snap $a-unfolded
  done
fi
exit 0
