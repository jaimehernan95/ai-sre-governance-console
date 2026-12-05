#!/usr/bin/env bash
# Check this machine can run the demo. Changes nothing.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"
load_env
FAILED=0
need() {  # need <command> <why>
  if have "$1"; then ok "$1"; else bad "$1 is missing: $2"; FAILED=1; fi
}
step "Tools"
need python3 "runs the agent and renders the manifests"
need helm    "installs Kyverno"
need curl    "downloads a pinned kubectl"
if [ "$CLUSTER_PROVIDER" = "kind" ]; then
  need kind   "creates the local cluster"
  need docker "kind runs its node as a container"
  if have docker && ! docker info >/dev/null 2>&1; then
    bad "docker is installed but not running"; FAILED=1
  fi
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' \
  && ok "python 3.10 or newer" || { bad "python 3.10 or newer is needed"; FAILED=1; }

if [ "$CLUSTER_PROVIDER" = "existing" ]; then
  step "Cluster"
  if k get ns >/dev/null 2>&1; then ok "context ${CLUSTER_CONTEXT} is reachable"
  else bad "cannot reach context ${CLUSTER_CONTEXT}"; FAILED=1; fi
fi

step "Ports"
for port in "$JAEGER_UI_PORT" "$OTLP_HTTP_PORT"; do
  if python3 -c "import socket,sys; s=socket.socket(); sys.exit(0 if s.connect_ex(('127.0.0.1',int(sys.argv[1]))) else 1)" "$port"; then
    ok "${port} is free"
  elif [ "$CLUSTER_PROVIDER" = "kind" ] && kind get clusters 2>/dev/null | grep -qx "$CLUSTER_NAME"; then
    ok "${port} is in use by this demo's own cluster"
  else
    bad "${port} is in use. Change JAEGER_UI_PORT / OTLP_HTTP_PORT in .env"; FAILED=1
  fi
done

[ "$FAILED" = 0 ] || die "preflight failed. Fix the items above and run it again."
ok "ready"
