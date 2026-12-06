#!/bin/bash
# Reference solution: apply the patch to the repository at the base commit.
set -euo pipefail
cd /app
git apply --whitespace=nowarn /solution/solution.patch
echo "[oracle] solution.patch applied"
