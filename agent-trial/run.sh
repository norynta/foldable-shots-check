#!/usr/bin/env bash
# Runs inside the emulator step. Never prints the token or what the app shows: this log is public.
set -uo pipefail
cd "$GITHUB_WORKSPACE"
mkdir -p out
adb install -r -g app.apk 2>&1 | tee out/install.txt
adb shell pm list packages | grep -qx "package:$PKG" || { echo "NOT INSTALLED"; exit 1; }
adb logcat -c
python3 agent-trial/relay.py & relay=$!
sleep 1
start=$(date +%s)
cd artemis
TRIAL_TOKEN= ANTHROPIC_API_KEY=unused ANTHROPIC_BASE_URL=http://127.0.0.1:8787 GOOGLE_API_KEY=unused GOOGLE_GEMINI_BASE_URL=http://127.0.0.1:8787 ARTEMIS_STANDALONE=1 ARTEMIS_TRACES_DIR="$GITHUB_WORKSPACE/out/traces" \
  timeout 2400 .venv/bin/artemis run "$(cat ../agent-trial/goal.txt)" --profile "$PROFILE" --locked-app "$PKG" --standalone > ../out/artemis.log 2>&1
code=$?
cd ..
echo "exit=$code seconds=$(( $(date +%s) - start ))" | tee out/result.txt
kill $relay
adb exec-out screencap -p > out/last.png
adb logcat -d -b crash > out/crash.txt
adb logcat -d | grep -E "FATAL EXCEPTION|ANR in|ReactNativeJS.*Error" | head -50 > out/errors.txt
echo "calls: $(wc -l < relay.jsonl 2>/dev/null || echo 0)"; cp relay.jsonl failed-*.json out/ 2>/dev/null
exit 0
