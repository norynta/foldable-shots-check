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
goal="$(cat agent-trial/goal.txt)"
for round in 1 2; do
  t=$(date +%s)
  (cd artemis && TRIAL_TOKEN= ANTHROPIC_API_KEY=unused ANTHROPIC_BASE_URL=http://127.0.0.1:8787 GOOGLE_API_KEY=unused GOOGLE_GEMINI_BASE_URL=http://127.0.0.1:8787 ARTEMIS_STANDALONE=1 ARTEMIS_TRACES_DIR="$GITHUB_WORKSPACE/out/traces" \
    timeout 1500 .venv/bin/artemis run "$goal" --profile "$PROFILE" --locked-app "$PKG" --standalone > ../out/artemis$round.log 2>&1)
  echo "round=$round exit=$? seconds=$(( $(date +%s) - t ))" | tee -a out/result.txt
  adb exec-out screencap -p > out/last$round.png
  # Round 2 starts with a clean app and is told what round 1 found, so one bad bug cannot hide the rest.
  goal="$(cat agent-trial/goal.txt)
An earlier tester already reported this. Do not repeat it. Test what they did not test, and what they only touched briefly: $(grep -oE "report_task_status\(.*" out/artemis1.log | tail -1 | cut -c1-2500)"
  adb shell pm clear "$PKG" > /dev/null
done
kill $relay
adb logcat -d -b crash > out/crash.txt
adb logcat -d | grep -E "FATAL EXCEPTION|ANR in|ReactNativeJS.*Error" | head -50 > out/errors.txt
echo "calls: $(wc -l < relay.jsonl 2>/dev/null || echo 0)"; cp relay.jsonl failed-*.json out/ 2>/dev/null
exit 0
