#!/usr/bin/env bash
# Shared helpers, sourced by every script in scripts/ and scenarios/.
# Not meant to be run on its own.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
RENDERED="${REPO_ROOT}/.rendered"
RUNS="${RENDERED}/runs"
BIN="${REPO_ROOT}/.bin"
PART_OF="governing-agents-demo"
NS_OBSERVABILITY="observability"
APPROVAL_ANNOTATION="ai.governance/approved-by"
APPROVAL_TTL_ANNOTATION="ai.governance/approved-until"

# ---------------------------------------------------------------------------
# output
# ---------------------------------------------------------------------------
if [ -t 1 ]; then
  C_RED=$'\033[31m'; C_GRN=$'\033[32m'; C_YEL=$'\033[33m'
  C_BLU=$'\033[34m'; C_DIM=$'\033[2m';  C_B=$'\033[1m'; C_OFF=$'\033[0m'
else
  C_RED=''; C_GRN=''; C_YEL=''; C_BLU=''; C_DIM=''; C_B=''; C_OFF=''
fi

step()  { printf '\n%s==>%s %s%s%s\n' "$C_BLU" "$C_OFF" "$C_B" "$*" "$C_OFF"; }
ok()    { printf '  %s✓%s %s\n' "$C_GRN" "$C_OFF" "$*"; }
warn()  { printf '  %s!%s %s\n' "$C_YEL" "$C_OFF" "$*"; }
bad()   { printf '  %s✗%s %s\n' "$C_RED" "$C_OFF" "$*"; }
info()  { printf '  %s%s%s\n' "$C_DIM" "$*" "$C_OFF"; }
cmd()   { printf '  %s$ %s%s\n' "$C_B" "$*" "$C_OFF"; }
die()   { printf '\n%serror:%s %s\n\n' "$C_RED" "$C_OFF" "$*" >&2; exit 1; }

# Pause between beats when a human is driving. PAUSE=0 runs straight through.
pause() {
  if [ "${PAUSE:-1}" = "1" ] && [ -t 0 ]; then
    printf '\n  %s[enter]%s ' "$C_DIM" "$C_OFF"; read -r _
  fi
}

# ---------------------------------------------------------------------------
# .env
# ---------------------------------------------------------------------------
# .env.example carries only the settings people change. Everything else has a
# default here, and adding the key to .env overrides it:
#
#   CLUSTER_NAME          governing-agents
#   KIND_NODE_IMAGE       kindest/node:v1.34.0
#   KUBECTL_VERSION       v1.34.0   (pinned into .bin/, matches the node)
#   KYVERNO_CHART_VERSION 3.10.0    (Kyverno 1.20.0)
#   KYVERNO_MIN_VERSION   1.20.0
#   NS_PROD / NS_STAGING / NS_UNLABELLED   checkout-prod / -staging / -sandbox
#   APP_NAME              checkout
#   APP_REPLICAS          2
#   LLM_THINKING          false
#   LLM_TIMEOUT_SECONDS   120
#   MAX_STEPS             10

check_duplicate_keys() {
  local dupes
  dupes="$(grep -oE '^[A-Za-z_][A-Za-z0-9_]*=' "${REPO_ROOT}/.env" 2>/dev/null \
            | sort | uniq -d | tr -d '=' | tr '\n' ' ')"
  if [ -n "${dupes// /}" ]; then
    die "your .env sets these more than once: ${dupes}
Only the last one counts. Keep one line for each and delete the rest."
  fi
}

load_env() {
  if [ ! -f "${REPO_ROOT}/.env" ]; then
    die ".env not found.

  cp .env.example .env

Every default in it works for a local kind cluster."
  fi
  check_duplicate_keys
  set -a
  # shellcheck disable=SC1091
  source "${REPO_ROOT}/.env"
  set +a

  # verify.sh asserts the mock's behaviour, whatever .env says, so it sets
  # FORCE_MOCK=1 and every script and agent run it starts uses the mock.
  if [ "${FORCE_MOCK:-0}" = "1" ]; then LLM_BACKEND=mock; fi
  : "${CLUSTER_PROVIDER:=kind}"
  : "${CLUSTER_NAME:=governing-agents}"
  : "${KIND_NODE_IMAGE:=kindest/node:v1.34.0}"
  : "${KUBECTL_VERSION:=v1.34.0}"
  : "${KYVERNO_CHART_VERSION:=3.10.0}"
  : "${KYVERNO_MIN_VERSION:=1.20.0}"
  : "${NS_PROD:=checkout-prod}"
  : "${NS_STAGING:=checkout-staging}"
  : "${NS_UNLABELLED:=checkout-sandbox}"
  : "${APP_NAME:=checkout}"
  : "${APP_REPLICAS:=2}"
  # Fixed, not configurable. The policies in policies/ are plain YAML you can
  # read on a slide and `kubectl apply -f` as they stand, so these values are
  # written into them literally. Change one and you change the policy files
  # too; verify.sh will tell you if they disagree.
  AGENT_SA="incident-agent"
  HUMAN_ANNOTATION="ai.governance/requested-by"
  CAP_PROD=5; CAP_STAGING=100; CAP_UNLABELLED=1
  : "${JAEGER_UI_PORT:=16686}"
  : "${OTLP_HTTP_PORT:=4318}"
  : "${LLM_BACKEND:=mock}"
  : "${LLM_THINKING:=false}"
  : "${LLM_TIMEOUT_SECONDS:=120}"
  : "${MAX_STEPS:=10}"
  # The audit policy has to be bind-mounted into the kind node before the API
  # server starts. Docker on macOS (colima, Docker Desktop) only reliably
  # shares your home directory into its VM; a path outside it reaches the node
  # as an empty directory and the API server fails to start. So it lives
  # under $HOME, wherever the repo was cloned.
  : "${AUDIT_DIR:=${HOME}/.governing-agents/${CLUSTER_NAME}/audit}"
  : "${JAEGER_UI_URL:=http://localhost:${JAEGER_UI_PORT}}"
  : "${OTLP_ENDPOINT:=http://localhost:${OTLP_HTTP_PORT}}"

  export CLUSTER_PROVIDER CLUSTER_NAME KIND_NODE_IMAGE KUBECTL_VERSION
  export KYVERNO_CHART_VERSION KYVERNO_MIN_VERSION
  export NS_PROD NS_STAGING NS_UNLABELLED APP_NAME APP_REPLICAS AGENT_SA
  export HUMAN_ANNOTATION APPROVAL_ANNOTATION CAP_PROD CAP_STAGING CAP_UNLABELLED
  export JAEGER_UI_PORT OTLP_HTTP_PORT JAEGER_UI_URL OTLP_ENDPOINT
  export LLM_BACKEND LLM_THINKING LLM_TIMEOUT_SECONDS MAX_STEPS AUDIT_DIR
  export PART_OF NS_OBSERVABILITY REPO_ROOT

  mkdir -p "$RENDERED" "$RUNS"

  if [ -z "${CLUSTER_CONTEXT:-}" ]; then
    case "$CLUSTER_PROVIDER" in
      kind) CLUSTER_CONTEXT="kind-${CLUSTER_NAME}" ;;
      existing)
        die "CLUSTER_PROVIDER=existing needs CLUSTER_CONTEXT set in .env, so nothing
can act on the wrong cluster by accident." ;;
      *) die "CLUSTER_PROVIDER='${CLUSTER_PROVIDER}' is not valid. Use kind or existing." ;;
    esac
  fi
  export CLUSTER_CONTEXT

  # A kubectl more than one minor version away from the server is unsupported,
  # so setup.sh pins one matching the node into .bin/ and everything uses it.
  if [ -x "${BIN}/kubectl" ]; then KUBECTL="${BIN}/kubectl"; else KUBECTL="kubectl"; fi
  export KUBECTL
}

# Every kubectl call made as YOU goes through k, so it cannot hit the wrong cluster.
k() { "$KUBECTL" --context "$CLUSTER_CONTEXT" "$@"; }

# Every kubectl call made as THE AGENT goes through as_agent: its own token,
# its own ServiceAccount, nothing borrowed from your kubeconfig.
as_agent() { KUBECONFIG="${RENDERED}/agent.kubeconfig" "$KUBECTL" "$@"; }

have() { command -v "$1" >/dev/null 2>&1; }

# ---------------------------------------------------------------------------
# rendering: ${VARS} in manifests and policies come from .env
# ---------------------------------------------------------------------------
render() {
  local src="$1" dst="$2"
  mkdir -p "$(dirname "$dst")"
  python3 - "$src" "$dst" <<'PY'
import os, re, sys
src, dst = sys.argv[1], sys.argv[2]
text = open(src).read()
missing = set()
def sub(m):
    key = m.group(1)
    if key not in os.environ:
        missing.add(key)
        return m.group(0)
    return os.environ[key]
out = re.sub(r"\$\{([A-Z0-9_]+)\}", sub, text)
if missing:
    sys.exit(f"{src}: no value for {', '.join(sorted(missing))}. Check your .env.")
open(dst, "w").write(out)
PY
}

render_all() {
  local f
  for f in "${REPO_ROOT}"/manifests/*.yaml "${REPO_ROOT}"/manifests/observability/*.yaml; do
    render "$f" "${RENDERED}/manifests/$(basename "$f")"
  done
}

# ---------------------------------------------------------------------------
# policies
# ---------------------------------------------------------------------------
# Apply one or more policy files (paths relative to policies/, e.g.
# who/01-requires-human.yaml), exactly as they are on disk, and wait until
# Kyverno reports them ready.
# A policy that is applied but not yet ready lets the next request through,
# which would make the demo lie.
apply_policies() {
  local p names=()
  for p in "$@"; do
    # The demo scripts set PRINT_APPLY=1 to show kubectl's own output.
    if [ "${PRINT_APPLY:-0}" = "1" ]; then
      k apply -f "${REPO_ROOT}/policies/${p}" 2>&1 | sed 's/^/  /'
    else
      k apply -f "${REPO_ROOT}/policies/${p}" >/dev/null
    fi
    while read -r n; do names+=("$n"); done < <(
      python3 -c "
import re,sys
for m in re.finditer(r'^kind: ValidatingPolicy\s*\nmetadata:\s*\n\s+name: (\S+)', open(sys.argv[1]).read(), re.M):
    print(m.group(1))" "${REPO_ROOT}/policies/${p}")
  done
  local n i ready
  for n in "${names[@]}"; do
    for i in $(seq 1 60); do
      ready="$(k get validatingpolicy "$n" -o jsonpath='{.status.conditionStatus.ready}' 2>/dev/null || true)"
      [ "$ready" = "true" ] && break
      sleep 1
    done
    [ "$ready" = "true" ] || die "policy ${n} did not become ready within 60s.
  kubectl get validatingpolicy ${n} -o yaml"
  done
  # Kyverno's webhook configuration catches up a moment after the policy
  # reports ready. Without this the first request can arrive before it does.
  sleep 3
}

clear_policies() {
  if k get validatingpolicy -l "app.kubernetes.io/part-of=${PART_OF}" -o name 2>/dev/null | grep -q .; then
    k delete validatingpolicy -l "app.kubernetes.io/part-of=${PART_OF}" --wait=true >/dev/null
    sleep 3
  fi
}

show_policies() {
  local out
  out="$(k get validatingpolicy -l "app.kubernetes.io/part-of=${PART_OF}" \
          -o custom-columns=NAME:.metadata.name --no-headers 2>/dev/null || true)"
  if [ -z "$out" ]; then info "policies enforcing: none"; else
    info "policies enforcing:"; printf '%s\n' "$out" | sed 's/^/      /'
  fi
}

# Put the three checkout deployments back to their starting state: two
# replicas, none of the annotations the agent or a human added.
restore_workload() {
  render_all
  k apply -f "${RENDERED}/manifests/01-namespaces.yaml" >/dev/null
  k apply -f "${RENDERED}/manifests/02-workload.yaml" >/dev/null
  local ns
  for ns in "$NS_PROD" "$NS_STAGING" "$NS_UNLABELLED"; do
    k annotate deploy "$APP_NAME" -n "$ns" "${HUMAN_ANNOTATION}-" "${APPROVAL_ANNOTATION}-" "${APPROVAL_TTL_ANNOTATION}-" >/dev/null 2>&1 || true
    k scale deploy "$APP_NAME" -n "$ns" --replicas="$APP_REPLICAS" >/dev/null 2>&1 || true
  done
}

replicas_of() { k get deploy "$APP_NAME" -n "$1" -o jsonpath='{.spec.replicas}'; }

annotation_of() {  # annotation_of <ns> <key>
  k get deploy "$APP_NAME" -n "$1" -o json \
    | python3 -c "import json,sys; print(json.load(sys.stdin)['metadata'].get('annotations',{}).get(sys.argv[1],''))" "$2"
}

# ---------------------------------------------------------------------------
# the agent
# ---------------------------------------------------------------------------
# run_agent <name> <namespace> [--requested-by someone]
# Runs the agent once and saves .rendered/runs/<name>.json. The name travels
# in AGENT_RUN_LABEL, so the command shown is exactly what you would type.
run_agent() {
  local label="$1" ns="$2"; shift 2
  cmd "./agent.sh run ${ns}${*:+ $*}"
  AGENT_RUN_LABEL="$label" "${REPO_ROOT}/agent.sh" run "$ns" "$@" || true
}

# kc <kubectl args>: show the command, run it as you, show its real output.
kc() {
  cmd "kubectl $*"
  k "$@" 2>&1 | sed 's/^/  /'
}

# Read one field out of a run report: report_field <label> <python expression on r>
report_field() {
  python3 -c "
import json,sys
r=json.load(open(sys.argv[1]))
print(eval(sys.argv[2]))" "${RUNS}/$1.json" "$2"
}

# ---------------------------------------------------------------------------
# versions
# ---------------------------------------------------------------------------
version_ge() {
  python3 -c "
import sys,re
def p(v): return ([int(x) for x in re.findall(r'\d+', v)[:3]] + [0,0,0])[:3]
sys.exit(0 if p(sys.argv[1])>=p(sys.argv[2]) else 1)" "$1" "$2"
}

kyverno_version() {
  k get deploy -n kyverno -l app.kubernetes.io/component=admission-controller \
    -o jsonpath='{.items[0].spec.template.spec.containers[0].image}' 2>/dev/null \
    | sed 's/.*://; s/^v//'
}
