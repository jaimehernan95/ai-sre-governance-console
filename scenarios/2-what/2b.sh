#!/usr/bin/env bash
# 2b, What: the same cap on every path that can change the replica count.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/scripts/lib/common.sh"
load_env
"${REPO_ROOT}/scripts/reset.sh" --quiet

step "2b"
cmd "kubectl apply -f policies/what/01-replica-cap.yaml -f policies/what/02-every-write-path.yaml"
PRINT_APPLY=1 apply_policies what/01-replica-cap.yaml what/02-every-write-path.yaml
kc get validatingpolicy
pause

run_agent 2b "$NS_PROD"
pause

step "2b: production"
kc get deploy "$APP_NAME" -n "$NS_PROD"
if [ "$CLUSTER_PROVIDER" = "kind" ]; then
  pause
  step "2b: the audit log"
  cmd "./scripts/audit-log.sh"
  "${REPO_ROOT}/scripts/audit-log.sh"
fi
