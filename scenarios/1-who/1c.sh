#!/usr/bin/env bash
# 1c, Who (JIT): prior approvals expire automatically via CEL time.now(),
# closing the "forgotten permanent approval" gap from 1b.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/scripts/lib/common.sh"
load_env
HUMAN="${DEMO_HUMAN:-alex@example.com}"
"${REPO_ROOT}/scripts/reset.sh" --quiet

step "1c: apply Who + JIT Expiring Approval policies"
cmd "kubectl apply -f policies/who/01-requires-human.yaml -f policies/who/02-requires-prior-approval.yaml -f policies/who/03-expiring-approval.yaml"
PRINT_APPLY=1 apply_policies \
  who/01-requires-human.yaml \
  who/02-requires-prior-approval.yaml \
  who/03-expiring-approval.yaml
kc get validatingpolicy
pause

step "1c: simulate a stale approval left over from a past incident"
EXPIRED_TS="2025-01-01T00:00:00Z"
cmd "kubectl annotate deploy ${APP_NAME} -n ${NS_PROD} ${APPROVAL_ANNOTATION}=${HUMAN} ai.governance/approved-until=${EXPIRED_TS} --overwrite"
k annotate deploy "$APP_NAME" -n "$NS_PROD" \
  "${APPROVAL_ANNOTATION}=${HUMAN}" \
  "ai.governance/approved-until=${EXPIRED_TS}" --overwrite 2>&1 | sed 's/^/  /'
pause

run_agent 1c-expired "$NS_PROD" --requested-by "$HUMAN"
pause

step "1c: a human grants a fresh 15-minute JIT approval window"
FRESH_TS="$(python3 -c 'import datetime; print((datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ"))')"
cmd "kubectl annotate deploy ${APP_NAME} -n ${NS_PROD} ${APPROVAL_ANNOTATION}=${HUMAN} ai.governance/approved-until=${FRESH_TS} --overwrite"
k annotate deploy "$APP_NAME" -n "$NS_PROD" \
  "${APPROVAL_ANNOTATION}=${HUMAN}" \
  "ai.governance/approved-until=${FRESH_TS}" --overwrite 2>&1 | sed 's/^/  /'
pause

run_agent 1c-approved "$NS_PROD" --requested-by "$HUMAN"
