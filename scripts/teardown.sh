#!/usr/bin/env bash
# Remove everything setup.sh created.
#
# On kind: deletes the cluster. On an existing cluster: deletes only what
# carries app.kubernetes.io/part-of=governing-agents-demo, and removes Kyverno
# only if this repo installed it.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"
load_env
if [ "$CLUSTER_PROVIDER" = "kind" ]; then
  step "Deleting kind cluster '${CLUSTER_NAME}'"
  kind delete cluster --name "$CLUSTER_NAME"
  rm -f "${AUDIT_DIR}/audit-policy.yaml"; rmdir "$AUDIT_DIR" 2>/dev/null || true
else
  step "Removing the demo from ${CLUSTER_CONTEXT}"
  clear_policies
  render_all
  k delete -f "${RENDERED}/manifests/jaeger.yaml" --ignore-not-found >/dev/null || true
  k delete -f "${RENDERED}/manifests/03-agent-rbac.yaml" --ignore-not-found >/dev/null || true
  k delete -f "${RENDERED}/manifests/01-namespaces.yaml" --ignore-not-found --wait=false >/dev/null || true
  if [ "$(cat "${RENDERED}/.kyverno-origin" 2>/dev/null)" = "installed-by-demo" ]; then
    helm uninstall kyverno -n kyverno --kube-context "$CLUSTER_CONTEXT" >/dev/null || true
    ok "Kyverno removed (this repo installed it)"
  else
    info "Kyverno left alone (it was there before this repo)"
  fi
fi
rm -rf "$RENDERED"
ok "done. .venv and .bin are kept; delete them by hand if you want."
