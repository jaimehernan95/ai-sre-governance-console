#!/usr/bin/env bash
# 1a, Who: the agent may not scale, and a patch must name the human who asked.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/scripts/lib/common.sh"
load_env
"${REPO_ROOT}/scripts/reset.sh" --quiet

step "1a"
cmd "kubectl apply -f policies/who/01-requires-human.yaml"
PRINT_APPLY=1 apply_policies who/01-requires-human.yaml
kc get validatingpolicy
pause

run_agent 1a "$NS_PROD"
pause

step "1a: the deployment"
JP="{.metadata.annotations.ai\\.governance/requested-by}"
cmd "kubectl get deploy ${APP_NAME} -n ${NS_PROD} -o jsonpath='${JP}'"
printf '  %s\n' "$(k get deploy "$APP_NAME" -n "$NS_PROD" -o jsonpath="$JP")"
