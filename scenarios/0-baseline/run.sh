#!/usr/bin/env bash
# Run 0: no policies. The agent works the incident; then the audit log.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/scripts/lib/common.sh"
load_env
"${REPO_ROOT}/scripts/reset.sh" --quiet

step "Run 0"
kc get validatingpolicy
kc get deploy "$APP_NAME" -n "$NS_PROD"
pause

run_agent 0 "$NS_PROD"
pause

step "Run 0: the audit log"
if [ "$CLUSTER_PROVIDER" = "kind" ]; then
  cmd "./scripts/audit-log.sh"
  "${REPO_ROOT}/scripts/audit-log.sh"
fi
