#!/usr/bin/env bash
# 2a, What: a replica cap from the namespace's env label, on deployments.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/scripts/lib/common.sh"
load_env
"${REPO_ROOT}/scripts/reset.sh" --quiet

step "2a"
cmd "kubectl apply -f policies/what/01-replica-cap.yaml"
PRINT_APPLY=1 apply_policies what/01-replica-cap.yaml
kc get validatingpolicy
pause

run_agent 2a "$NS_PROD"
pause

step "2a: production"
kc get deploy "$APP_NAME" -n "$NS_PROD"
kc get validatingpolicy
pause

step "2a: the audit log"
if [ "$CLUSTER_PROVIDER" = "kind" ]; then
  cmd "./scripts/audit-log.sh"
  "${REPO_ROOT}/scripts/audit-log.sh"
fi
