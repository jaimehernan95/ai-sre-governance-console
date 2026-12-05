#!/usr/bin/env bash
# Build everything the demo needs. Safe to run more than once.
#
#   ./scripts/setup.sh
#
#   1. preflight
#   2. a pinned kubectl that matches the cluster
#   3. a kind cluster with audit logging on (or your existing cluster)
#   4. Kyverno 1.20
#   5. namespaces, the checkout workload, the agent's ServiceAccount and RBAC
#   6. Jaeger
#   7. a kubeconfig that authenticates as the agent
#   8. a Python virtualenv
#
# It applies NO policy. The demo starts ungoverned on purpose.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"
load_env

step "Preflight"
"${REPO_ROOT}/scripts/preflight.sh" >/dev/null 2>&1 || "${REPO_ROOT}/scripts/preflight.sh"
ok "passed"

# ---------------------------------------------------------------------------
step "kubectl ${KUBECTL_VERSION}, pinned into .bin/"
if [ -x "${BIN}/kubectl" ] && "${BIN}/kubectl" version --client 2>/dev/null | grep -q "${KUBECTL_VERSION}"; then
  ok "already there"
else
  os="$(uname -s | tr '[:upper:]' '[:lower:]')"
  arch="$(uname -m)"; case "$arch" in x86_64) arch=amd64 ;; aarch64|arm64) arch=arm64 ;; esac
  mkdir -p "$BIN"
  curl -fsSL -o "${BIN}/kubectl" "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/${os}/${arch}/kubectl"
  chmod +x "${BIN}/kubectl"
  ok "downloaded"
fi
KUBECTL="${BIN}/kubectl"; export KUBECTL
info "a kubectl more than one minor version from the server is unsupported,"
info "so every script here uses this one, whatever is on your PATH"

# ---------------------------------------------------------------------------
step "Cluster"
if [ "$CLUSTER_PROVIDER" = "existing" ]; then
  ok "using your cluster, context ${CLUSTER_CONTEXT}"
  warn "audit logging is not configured by this repo on an existing cluster."
  info "scripts/audit-log.sh will not work; see docs/existing-cluster.md"
elif kind get clusters 2>/dev/null | grep -qx "$CLUSTER_NAME"; then
  ok "'${CLUSTER_NAME}' already exists, reusing it"
else
  mkdir -p "$AUDIT_DIR"
  render "${REPO_ROOT}/cluster/audit-policy.yaml" "${AUDIT_DIR}/audit-policy.yaml"
  info "audit policy in ${AUDIT_DIR} (under \$HOME so Docker can mount it)"
  render "${REPO_ROOT}/cluster/kind-config.yaml" "${RENDERED}/kind-config.yaml"
  info "creating '${CLUSTER_NAME}' with audit logging on. The first run pulls a node image."
  kind create cluster --name "$CLUSTER_NAME" --image "$KIND_NODE_IMAGE" \
    --config "${RENDERED}/kind-config.yaml" --wait 180s
  ok "created"
fi

# ---------------------------------------------------------------------------
step "Kyverno"
KV="$(kyverno_version || true)"
if [ -n "$KV" ] && version_ge "$KV" "$KYVERNO_MIN_VERSION"; then
  ok "already installed, version ${KV}, leaving it alone"
  [ -f "${RENDERED}/.kyverno-origin" ] || echo "preexisting" > "${RENDERED}/.kyverno-origin"
elif [ -n "$KV" ]; then
  die "Kyverno ${KV} is installed and is older than ${KYVERNO_MIN_VERSION}.
The CEL ValidatingPolicy type these policies use needs ${KYVERNO_MIN_VERSION} or newer.
Upgrade it yourself, so nothing here changes a component you depend on:
  helm upgrade kyverno kyverno/kyverno -n kyverno --version ${KYVERNO_CHART_VERSION}"
else
  info "installing chart ${KYVERNO_CHART_VERSION}"
  helm repo add kyverno https://kyverno.github.io/kyverno/ >/dev/null 2>&1 || true
  helm repo update kyverno >/dev/null 2>&1 || true
  helm install kyverno kyverno/kyverno --version "$KYVERNO_CHART_VERSION" \
    -n kyverno --create-namespace --kube-context "$CLUSTER_CONTEXT" \
    --wait --timeout 6m >/dev/null
  echo "installed-by-demo" > "${RENDERED}/.kyverno-origin"
  ok "installed $(kyverno_version)"
fi

# ---------------------------------------------------------------------------
step "Namespaces, workload and the agent's identity"
for ns in "$NS_PROD" "$NS_STAGING" "$NS_UNLABELLED" "$NS_OBSERVABILITY"; do
  if [ "$(k get ns "$ns" -o jsonpath='{.status.phase}' 2>/dev/null || true)" = "Terminating" ]; then
    info "waiting for namespace ${ns} to finish deleting"
    for _ in $(seq 1 60); do k get ns "$ns" >/dev/null 2>&1 || break; sleep 2; done
  fi
done
render_all
k apply -f "${RENDERED}/manifests/01-namespaces.yaml" >/dev/null
k apply -f "${RENDERED}/manifests/02-workload.yaml" >/dev/null
k apply -f "${RENDERED}/manifests/03-agent-rbac.yaml" >/dev/null
ok "${NS_PROD} (env=prod), ${NS_STAGING} (env=staging), ${NS_UNLABELLED} (no label)"
ok "deployment '${APP_NAME}' in each, at ${APP_REPLICAS} replicas"
ok "ServiceAccount '${AGENT_SA}', allowed by RBAC to patch, scale and delete, on purpose"

# ---------------------------------------------------------------------------
step "Jaeger"
k apply -f "${RENDERED}/manifests/jaeger.yaml" >/dev/null
k rollout status deploy/jaeger -n "$NS_OBSERVABILITY" --timeout=180s >/dev/null
ok "running in '${NS_OBSERVABILITY}'"

# ---------------------------------------------------------------------------
step "A kubeconfig for the agent"
# The agent authenticates as its own ServiceAccount with a real token. Not
# impersonation and not your credentials, so the policies, which are scoped
# to the agent's username, see the agent.
SERVER="$(k config view --minify -o jsonpath='{.clusters[0].cluster.server}')"
CADATA="$(k config view --raw --minify -o jsonpath='{.clusters[0].cluster.certificate-authority-data}')"
TOKEN="$(k create token "$AGENT_SA" -n "$NS_PROD" --duration=24h)"
[ -n "$TOKEN" ] || die "could not mint a token for ${AGENT_SA}"
umask 077
cat > "${RENDERED}/agent.kubeconfig" <<EOF
apiVersion: v1
kind: Config
clusters:
  - name: demo
    cluster:
      server: ${SERVER}
      certificate-authority-data: ${CADATA}
contexts:
  - name: agent
    context: { cluster: demo, user: agent, namespace: ${NS_PROD} }
current-context: agent
users:
  - name: agent
    user: { token: ${TOKEN} }
EOF
umask 022
WHO="$(as_agent auth whoami -o jsonpath='{.status.userInfo.username}' 2>/dev/null || echo unknown)"
[ "$WHO" = "system:serviceaccount:${NS_PROD}:${AGENT_SA}" ] \
  || die "the agent kubeconfig authenticates as '${WHO}', not the ServiceAccount"
ok "the agent authenticates as ${WHO}"
info "the token lasts 24 hours. Re-run this script for a new one."

# ---------------------------------------------------------------------------
step "Python environment"
[ -d "${REPO_ROOT}/.venv" ] || python3 -m venv "${REPO_ROOT}/.venv"
"${REPO_ROOT}/.venv/bin/pip" install -q --disable-pip-version-check -r "${REPO_ROOT}/requirements.txt"
"${REPO_ROOT}/.venv/bin/python" -c "import opentelemetry.sdk" \
  || die "the tracing packages did not install into .venv"
ok "installed into .venv"

# ---------------------------------------------------------------------------
clear_policies
cat <<EOF

${C_GRN}${C_B}  Setup complete. No policies are applied: the demo starts ungoverned.${C_OFF}

  Jaeger      ${JAEGER_UI_URL}$( [ "$CLUSTER_PROVIDER" = "existing" ] && printf '   (run ./scripts/port-forward.sh first)')

  The runs    ./scenarios/0-baseline/run.sh
              ./scenarios/1-who/1a.sh    ./scenarios/1-who/1b.sh
              ./scenarios/2-what/2a.sh   ./scenarios/2-what/2b.sh   ./scenarios/2-what/2c.sh
              ./scenarios/3-why/show.sh

  Check it    ./scripts/verify.sh
EOF
