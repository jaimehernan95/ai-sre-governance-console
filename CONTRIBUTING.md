# Contributing

Contributions, bug reports, new Kyverno CEL policy patterns, and real-LLM benchmark results are very welcome!

## Ways to Contribute

1. **New Admission Policies (`policies/`):**
   - Guard additional Kubernetes resources or subresources (`pods/exec`, `secrets`, `horizontalpodautoscalers`, `networkpolicies`, CPU/memory limit mutations).
   - All policies target Kyverno 1.20+ CEL `ValidatingPolicy` (`policies.kyverno.io/v1`).
2. **Real-Model Benchmarks (`scripts/behaviour-test.sh`):**
   - Run `./scripts/behaviour-test.sh 10 1a 1b 2a 2b` against local or hosted OpenAI-compatible models (Qwen, Llama, Claude, GPT, Gemini) and share how often models switch write paths or fabricate caller annotations when refused.
3. **Governance Console & Integrations (`console/`):**
   - ChatOps integrations (Slack, Microsoft Teams, PagerDuty webhooks), OIDC/JWT cryptographic lease verification, or MCP tool-call proxy guardrails.

## Local Development

### Option A: Quick UI & Sandbox Development (No Kubernetes Required)
If you only want to work on the Governance Console UI or simulation engine:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
DEMO_SANDBOX=true ./console.sh
```

Open `http://localhost:8090`.

### Option B: Full Kubernetes + Kyverno + Jaeger Stack
Requires Docker (4 CPUs, ~5 GB RAM), `kind`, `helm` 3, and Python 3.10+:

```bash
cp .env.example .env
./scripts/setup.sh
./scripts/verify.sh
./console.sh
```

## Pull Request Checklist

- Keep `.env`, kubeconfigs, and API keys out of commits (verified by `.gitignore`).
- Ensure `./scripts/verify.sh` passes (`48 passed, 0 failed`) when touching core agent or policy files.
- Keep zero-API-key execution (`LLM_BACKEND=mock`) working out of the box.

By contributing to this repository, you agree that your contributions will be licensed under the [MIT License](LICENSE).
