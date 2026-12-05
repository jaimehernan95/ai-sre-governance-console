#!/usr/bin/env bash
# 3, Why: nothing new is applied. Read back what the earlier runs recorded.
#
#   ./scenarios/3-why/show.sh            the traces of runs 2b, 2a and 0
#   ./scenarios/3-why/show.sh 1a 1b      any runs you name
#
# Or open Jaeger at JAEGER_UI_URL (http://localhost:16686 on kind).
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/scripts/lib/common.sh"
load_env
RUNS_TO_SHOW=("$@"); [ ${#RUNS_TO_SHOW[@]} -gt 0 ] || RUNS_TO_SHOW=(2b 2a 0)

for l in "${RUNS_TO_SHOW[@]}"; do
  [ -f "${RUNS}/${l}.json" ] || { warn "no run called ${l}. Run the scenarios first."; continue; }
  step "3: run ${l}"
  cmd "./agent.sh trace ${l}"
  "${REPO_ROOT}/agent.sh" trace "$l"
  pause
done
