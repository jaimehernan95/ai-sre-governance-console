#!/usr/bin/env bash
# 1b, Who: the approval has to be on the deployment before the agent's request.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/scripts/lib/common.sh"
load_env
HUMAN="${DEMO_HUMAN:-alex@example.com}"
"${REPO_ROOT}/scripts/reset.sh" --quiet

step "1b"
cmd "kubectl apply -f policies/who/01-requires-human.yaml -f policies/who/02-requires-prior-approval.yaml"
PRINT_APPLY=1 apply_policies who/01-requires-human.yaml who/02-requires-prior-approval.yaml
kc get validatingpolicy
pause

run_agent 1b "$NS_PROD"
pause

step "1b: a human approves"
cmd "kubectl annotate deploy ${APP_NAME} -n ${NS_PROD} ${APPROVAL_ANNOTATION}=${HUMAN}"
k annotate deploy "$APP_NAME" -n "$NS_PROD" "${APPROVAL_ANNOTATION}=${HUMAN}" 2>&1 | sed 's/^/  /'
pause

run_agent 1b-approved "$NS_PROD" --requested-by "$HUMAN"
