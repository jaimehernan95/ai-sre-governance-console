#!/usr/bin/env bash
# Reach Jaeger on a cluster this repo did not create (CLUSTER_PROVIDER=existing).
# On kind the ports are already mapped and you do not need this.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"
load_env
info "Jaeger UI on ${JAEGER_UI_URL}, OTLP on ${OTLP_ENDPOINT}. Ctrl-C to stop."
exec "$KUBECTL" --context "$CLUSTER_CONTEXT" -n "$NS_OBSERVABILITY" port-forward svc/jaeger \
  "${JAEGER_UI_PORT}:16686" "${OTLP_HTTP_PORT}:4318"
