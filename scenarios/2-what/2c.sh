#!/usr/bin/env bash
# 2c, What: the identical request under the identical policies, in staging.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/scripts/lib/common.sh"
load_env
"${REPO_ROOT}/scripts/reset.sh" --quiet

step "2c"
cmd "kubectl apply -f policies/what/01-replica-cap.yaml -f policies/what/02-every-write-path.yaml"
PRINT_APPLY=1 apply_policies what/01-replica-cap.yaml what/02-every-write-path.yaml
kc get ns "$NS_PROD" "$NS_STAGING" -L env
pause

run_agent 2c "$NS_STAGING"
