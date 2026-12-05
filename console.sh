#!/usr/bin/env bash
# Start the AgentGuard K8s Governance & JIT Approval Console.
#
#   ./console.sh              listens on http://localhost:8090
#   PORT=9000 ./console.sh    custom port
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
PY="${ROOT}/.venv/bin/python"
if [ ! -x "$PY" ]; then
  PY="python3"
fi
exec "$PY" -m console "$@"
