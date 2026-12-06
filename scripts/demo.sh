#!/usr/bin/env bash
# Walkthrough for the demo video (docs/DEMO.md). Run it from anywhere and press Enter between steps.
# Needs Docker running and the venv from the README. Writes only to runs/ (git-ignored), never to output/.
#   scripts/demo.sh                 replay the submitted run's results, re-check them with Harbor
#   DEMO_FULL_RUN=1 scripts/demo.sh also start a fresh full run (needs ANTHROPIC_API_KEY, ~25 min, ~$13)
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python
TASK=click-option-conflicts-with

step() { printf '\n\033[1;36m== %s ==\033[0m\n' "$1"; read -rp "(Enter) " _; }
show() { printf '\033[2m$ %s\033[0m\n' "$*"; "$@"; }

step "1. Input: one repository at a real release commit"
show cat configs/click.toml

step "2. The machinery without a model: fixture task -> verify -> package -> Harbor -> mutation"
show "$PY" -m factory selftest

if [[ "${DEMO_FULL_RUN:-0}" == "1" ]]; then
  step "3. A fresh end-to-end run (Claude Opus 5.5)"
  show "$PY" -m factory run --run-dir "runs/demo-$(date +%Y%m%d-%H%M)"
fi

step "3a. Ideation: 14 ideas across behaviour categories"
"$PY" - <<'EOF'
import json
for i in json.load(open("output/run/ideas.json"))["ideas"]:
    print(f"  {i['category']:18} {i['slug']:32} realism={i['realism']} size={i['size']}")
EOF

step "3b. Screening and selection: one task per category, variation judged"
"$PY" - <<'EOF'
import json
s = json.load(open("output/run/selection.json"))
print("  selected:", ", ".join(s["selected"]))
for r in s["rejected"]:
    print(f"  rejected: {r['slug']}: {'; '.join(r['reasons'])}")
print("  variation judge:", s["variation_check"])
EOF

step "3c. The implementation agent at work (tool calls from one transcript)"
"$PY" - <<'EOF'
import json
for line in open("output/run/work/bool-type-value-completion/agent_transcript.jsonl"):
    r = json.loads(line)
    if r["kind"] == "tool":
        d = r["data"]
        print(f"  {d['name']:28} {json.dumps(d['input'])[:90]}")
EOF

step "3d. Verification caught a problem; the same agent repaired it"
"$PY" - <<'EOF'
import json
for n in (1, 2):
    v = json.load(open(f"output/run/work/bool-type-value-completion/verification-{n}.json"))
    print(f"  round {n}: ok={v['ok']}")
    for p in v["problems"]:
        print("    -", p[:300])
EOF

step "4. One task package: $TASK"
show ls -R "output/tasks/$TASK" | head -30
show sed -n 1,40p "output/tasks/$TASK/instruction.md"
step "4b. task.toml and the environment"
show cat "output/tasks/$TASK/task.toml"
show cat "output/tasks/$TASK/environment/Dockerfile"
step "4c. The verifier"
show cat "output/tasks/$TASK/tests/test.sh"
show "$PY" -c "import json; t='output/tasks/$TASK/tests/'; print('fail_to_pass:', len(json.load(open(t+'fail_to_pass.json'))), ' pass_to_pass:', len(json.load(open(t+'pass_to_pass.json'))))"

step "5. Validation matrix: Harbor nop (expect 0.0) and oracle (expect 1.0) for all five tasks"
show "$PY" -m factory validate output/tasks --evidence "runs/demo-validation-$(date +%H%M%S)"

step "5b. Mutation testing and the run report"
show sed -n '/^## Mutation testing/,/^## Ideation/p' output/run/REPORT.md

REUSE=examples/itsdangerous-2.2.0
step "6. Same engine, another repository: only a config file changes"
show cat configs/itsdangerous.toml
step "6b. The factory derived this repository's variation categories itself"
"$PY" - <<EOF
import json
p = json.load(open("$REUSE/run/profile.json"))
print("  source:", p["source"], "| users:", p["profile"]["users"])
for c in p["profile"]["categories"]:
    print(f"  {c['id']:42} {c['help'][:70]}")
EOF
step "6c. The machinery on the new repository, live (no model needed)"
show "$PY" -m factory selftest --config configs/itsdangerous.toml --run-dir runs/demo-selftest-itsdangerous
step "6d. The full run on itsdangerous: tasks and their validation"
"$PY" - <<EOF
import json
for r in json.load(open("$REUSE/evidence/validation.json")):
    print(f"  {r['task']:52} {r['agent']:7} reward={r['reward']} expected={r['expected']} {'OK' if r['ok'] else 'MISMATCH'}")
EOF

printf '\n\033[1;36m== Done ==\033[0m\n'
