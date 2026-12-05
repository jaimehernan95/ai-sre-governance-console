#!/usr/bin/env bash
# Back to the starting state without tearing anything down.
#
#   ./scripts/reset.sh            policies off, workload restored, traces KEPT
#   ./scripts/reset.sh --traces   the same, and Jaeger emptied too
#
# Traces are kept by default because the Why run reads the traces of the
# earlier runs.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"
load_env
QUIET=0; TRACES=0
for a in "$@"; do case "$a" in --quiet) QUIET=1 ;; --traces) TRACES=1 ;; esac; done

clear_policies
restore_workload
# scripts/audit-log.sh shows entries from here on by default, so the writes
# this reset just made are not mixed in with the agent's. The pause matters:
# the marker is the Mac's clock and the audit log is the cluster node's, and
# tens of milliseconds of drift between them was enough to let the reset's
# last write appear on screen in Run 0.
sleep 1
python3 -c 'import datetime; print(datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"))' > "${RENDERED}/last-reset"
[ "$QUIET" = 1 ] || ok "no policies, ${APP_NAME} at ${APP_REPLICAS} replicas everywhere, annotations cleared"

if [ "$TRACES" = 1 ]; then
  k rollout restart deploy/jaeger -n "$NS_OBSERVABILITY" >/dev/null
  k rollout status deploy/jaeger -n "$NS_OBSERVABILITY" --timeout=120s >/dev/null
  rm -f "${RUNS}"/*.json
  [ "$QUIET" = 1 ] || ok "Jaeger restarted and run records cleared"
fi
