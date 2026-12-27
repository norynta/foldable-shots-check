#!/usr/bin/env bash
# Runs inside the emulator step. Never prints the token or what the app shows: this log is public.
set -uo pipefail
cd "$GITHUB_WORKSPACE"; mkdir -p out
adb install -r -g app.apk > out/install.txt 2>&1
adb shell pm list packages | grep -qx "package:$PKG" || { echo "NOT INSTALLED"; exit 1; }
case "$MODE" in checks) s=checks.py ;; *) s=agent.py ;; esac
timeout 3600 python3 "tester/$s" "$NAME" "$PKG" out 2> out/stderr.txt; code=$?
adb logcat -d | grep -E "FATAL EXCEPTION|ANR in|ReactNativeJS.*Error" | head -50 > out/errors.txt
exit $code
