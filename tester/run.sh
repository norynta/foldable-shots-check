#!/usr/bin/env bash
# Runs inside the emulator step. Never prints the token or what the app shows: this log is public.
set -uo pipefail
cd "$GITHUB_WORKSPACE"; mkdir -p out
adb install -r -g app.apk > out/install.txt 2>&1
adb shell pm list packages | grep -qx "package:$PKG" || { echo "NOT INSTALLED"; exit 1; }
# Plain start at normal size, before any test tool touches the phone.
adb logcat -c; adb shell monkey -p "$PKG" -c android.intent.category.LAUNCHER 1 > /dev/null 2>&1; sleep 12
adb exec-out screencap -p > out/plain.png; adb logcat -d -b crash > out/plain-crash.txt; echo "plain start: $(grep -c FATAL out/plain-crash.txt) crashes"
case "$MODE" in checks) s=checks.py ;; *) s=agent.py ;; esac
timeout 3600 python3 "tester/$s" "$NAME" "$PKG" out 2> out/stderr.txt; code=$?
adb logcat -d | grep -E "FATAL EXCEPTION|ANR in|ReactNativeJS.*Error" | head -50 > out/errors.txt
adb logcat -d -b crash > out/crash.txt
exit $code
