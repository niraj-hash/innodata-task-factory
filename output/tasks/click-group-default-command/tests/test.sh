#!/bin/bash
# Harbor verifier for a Task Factory task. Harbor copies tests/ to /tests and runs this.
# Writes the reward to /logs/verifier/reward.txt (0.0 .. 1.0).
set -uo pipefail

BASE_COMMIT="cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
LOG_DIR=/logs/verifier
mkdir -p "$LOG_DIR"
echo 0 > "$LOG_DIR/reward.txt"   # pessimistic default, replaced by grade.py below

cd /app || { echo "[verifier] /app missing"; exit 0; }
git config --global --add safe.directory /app >/dev/null 2>&1 || true

# Evidence: keep a copy of everything the agent changed relative to the base commit.
git add -A >/dev/null 2>&1 && git diff --cached --binary "$BASE_COMMIT" > "$LOG_DIR/agent.patch" 2>/dev/null
git reset -q >/dev/null 2>&1 || true

# 1. Restore tests/ exactly as it was at the base commit (the agent cannot weaken
#    existing tests), then add the hidden feature tests.
git checkout -q "$BASE_COMMIT" -- tests
git clean -fdq -- tests
if ! git apply --whitespace=nowarn /tests/test.patch; then
  echo "[verifier] hidden test patch did not apply; reward 0"
  exit 0
fi

# 2. Run the whole suite; the tf_report plugin records every test's outcome.
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/tests/harness TF_REPORT="$LOG_DIR/results.json" \
  timeout 900 python -m pytest -p tf_report -p no:cacheprovider --continue-on-collection-errors -q tests > "$LOG_DIR/pytest.log" 2>&1
tail -n 15 "$LOG_DIR/pytest.log"

# 3. Grade against fail_to_pass.json / pass_to_pass.json.
python /tests/harness/grade.py \
  --results "$LOG_DIR/results.json" \
  --fail-to-pass /tests/fail_to_pass.json \
  --pass-to-pass /tests/pass_to_pass.json \
  --reward "$LOG_DIR/reward.txt" \
  --report "$LOG_DIR/grading.json"
exit 0
