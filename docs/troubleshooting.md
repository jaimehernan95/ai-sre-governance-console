# Troubleshooting

**`Error from server (Forbidden)` during a run.** RBAC refused, so admission
never ran. The agent's ClusterRole did not apply. Re-run `./scripts/setup.sh`.

**The agent is never refused.** Either no policy is applied
(`kubectl get validatingpolicy`), or the agent is not running as its
ServiceAccount: `./agent.sh whoami` should print
`system:serviceaccount:checkout-prod:incident-agent`. The token in
`.rendered/agent.kubeconfig` lasts 24 hours; `./scripts/setup.sh` mints a
new one.

**A policy shows `generated: false` and "skip generating
ValidatingAdmissionPolicy".** Normal. Readiness is
`status.conditionStatus.ready: true`, which the scripts wait for.

**An older `kyverno.io/v1` ClusterPolicy will not apply.** Kyverno 1.20
removed that engine and refuses those at apply time. Rewrite it as a
`ValidatingPolicy` (Kyverno's migration guide: `/docs/guides/migration-to-cel`).

**Jaeger shows nothing.** Check http://localhost:16686 loads. Spans are sent
when the agent exits; give it a second. On an existing cluster, run
`./scripts/port-forward.sh`.

**`port is in use` in preflight.** Change `JAEGER_UI_PORT` or
`OTLP_HTTP_PORT` in `.env` before creating the cluster.

**A real model returns something that is not JSON.** The agent takes the
first JSON object with a `"tool"` key and ignores `<think>` blocks and code
fences. If your model still fails, try `LLM_THINKING=false` (the default) or
a larger model.

**A real model loops.** Runs stop after `MAX_STEPS` (default 10) with outcome
`step-limit`.
