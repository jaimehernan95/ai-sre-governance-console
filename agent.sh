#!/usr/bin/env bash
# The agent, from the repo root.
#
#   ./agent.sh run checkout-prod
#   ./agent.sh run checkout-prod --requested-by you@example.com
#   ./agent.sh trace            the last run's trace, from Jaeger
#   ./agent.sh whoami
#
# The model it uses is set in .env (LLM_BACKEND and friends).
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "No .venv yet. Run ./scripts/setup.sh first." >&2
  exit 2
fi
exec .venv/bin/python -m agent "$@"
