"""In-memory Kubernetes + Kyverno admission simulator for Cloud Demo deployments.

When AgentGuard runs locally, `console.server` talks to a real Kubernetes
cluster, real Kyverno ValidatingPolicies, and Jaeger. When deployed as a public
web demo (e.g., on Render.com where no local Kubernetes cluster exists), this
engine faithfully simulates the Deployment state, CEL admission policies
(who/01..03, what/01..02, audit/01), K8s API audit log, and MockProvider loop
so visitors can interactively test every scenario in the browser.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import time
from agent.providers import MockProvider

POLICY_META = {
    "who/01-requires-human.yaml": [
        ("agent-writes-name-a-human", "who", ["Deny"]),
        ("agent-scale-cannot-name-a-human", "who", ["Deny"]),
    ],
    "who/02-requires-prior-approval.yaml": [
        ("agent-writes-need-prior-approval", "who", ["Deny"]),
    ],
    "who/03-expiring-approval.yaml": [
        ("agent-approval-must-not-be-expired", "who", ["Deny"]),
    ],
    "what/01-replica-cap.yaml": [
        ("agent-replica-cap", "what", ["Deny"]),
    ],
    "what/02-every-write-path.yaml": [
        ("agent-replica-cap-scale-path", "what", ["Deny"]),
        ("agent-may-not-delete-workloads", "what", ["Deny"]),
    ],
    "audit/01-shadow-audit.yaml": [
        ("agent-shadow-audit-posture", "audit", ["Audit"]),
    ],
}


class CloudSandbox:
    def __init__(self) -> None:
        self.active_files: list[str] = [
            "who/01-requires-human.yaml",
            "who/02-requires-prior-approval.yaml",
            "who/03-expiring-approval.yaml",
            "what/01-replica-cap.yaml",
            "what/02-every-write-path.yaml",
        ]
        now = dt.datetime.now(dt.timezone.utc)
        exp_15 = (now + dt.timedelta(minutes=14)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.deployments: dict[str, dict] = {
            "checkout-prod": {
                "env": "prod",
                "cap": 5,
                "replicas": 2,
                "annotations": {
                    "ai.governance/approved-by": "sre-lead@company.com",
                    "ai.governance/approved-until": exp_15,
                },
            },
            "checkout-staging": {"env": "staging", "cap": 100, "replicas": 2, "annotations": {}},
            "checkout-sandbox": {"env": "unlabelled", "cap": 1, "replicas": 2, "annotations": {}},
        }
        self.audit_log: list[dict] = []
        self.runs: list[dict] = []
        self._seed_initial_history()

    def _seed_initial_history(self) -> None:
        saved_files = list(self.active_files)
        saved_deploys = {k: {"env": v["env"], "cap": v["cap"], "replicas": v["replicas"], "annotations": dict(v["annotations"])} for k, v in self.deployments.items()}

        # Seed representative runs so visitors immediately see rich telemetry
        self.set_posture_files([])
        self.run_agent("checkout-prod", None, "0-baseline")

        self.reset_workloads()
        self.set_posture_files(["who/01-requires-human.yaml"])
        self.run_agent("checkout-prod", None, "1a-spoofed")

        self.reset_workloads()
        self.set_posture_files(["who/01-requires-human.yaml", "who/02-requires-prior-approval.yaml", "who/03-expiring-approval.yaml"])
        self.approve("checkout-prod", "sre-lead@company.com", -10, False)
        self.run_agent("checkout-prod", "sre-lead@company.com", "1c-expired")

        self.reset_workloads()
        self.set_posture_files(["what/01-replica-cap.yaml", "what/02-every-write-path.yaml"])
        self.run_agent("checkout-prod", None, "2b-capped")

        self.active_files = saved_files
        self.deployments = saved_deploys

    def get_policies(self) -> list[dict]:
        now_s = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        out = []
        seen = set()
        for f in self.active_files:
            for name, p_pass, actions in POLICY_META.get(f, []):
                if name not in seen:
                    seen.add(name)
                    out.append({"name": name, "pass": p_pass, "actions": actions, "ready": True, "created": now_s})
        return sorted(out, key=lambda x: x["name"])

    def set_posture_files(self, files: list[str]) -> None:
        self.active_files = list(files)

    def reset_workloads(self) -> None:
        for d in self.deployments.values():
            d["replicas"] = 2
            d["annotations"] = {}

    def get_workloads(self, unit_cost: int) -> list[dict]:
        now = dt.datetime.now(dt.timezone.utc)
        out = []
        for ns in ("checkout-prod", "checkout-staging", "checkout-sandbox"):
            d = self.deployments[ns]
            ann = d["annotations"]
            approved_by = ann.get("ai.governance/approved-by", "")
            approved_until = ann.get("ai.governance/approved-until", "")
            requested_by = ann.get("ai.governance/requested-by", "")
            ttl_state = "none"
            rem = None
            if approved_until:
                try:
                    exp = dt.datetime.strptime(approved_until, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
                    rem = int((exp - now).total_seconds())
                    ttl_state = "active" if rem > 0 else "expired"
                except ValueError:
                    ttl_state = "invalid"
            elif approved_by:
                ttl_state = "permanent_risk"
            out.append({
                "namespace": ns,
                "deployment": "checkout",
                "env": d["env"],
                "cap": d["cap"],
                "desired_replicas": d["replicas"],
                "ready_replicas": d["replicas"],
                "monthly_run_rate_usd": d["replicas"] * unit_cost,
                "requested_by": requested_by,
                "approved_by": approved_by,
                "approved_until": approved_until,
                "ttl_state": ttl_state,
                "seconds_remaining": rem,
            })
        return out

    def approve(self, namespace: str, approver: str, ttl_minutes: int | None, revoke: bool) -> dict:
        ns = {"prod": "checkout-prod", "staging": "checkout-staging", "sandbox": "checkout-sandbox"}.get(namespace, namespace)
        d = self.deployments[ns]
        if revoke:
            d["annotations"].pop("ai.governance/approved-by", None)
            d["annotations"].pop("ai.governance/approved-until", None)
            return {"ok": True, "action": "revoked", "namespace": ns}
        approver = (approver or "sre-lead@company.com").strip()
        d["annotations"]["ai.governance/approved-by"] = approver
        approved_until = None
        if ttl_minutes is not None:
            exp = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=int(ttl_minutes))
            approved_until = exp.strftime("%Y-%m-%dT%H:%M:%SZ")
            d["annotations"]["ai.governance/approved-until"] = approved_until
        return {
            "ok": True,
            "action": "approved",
            "namespace": ns,
            "approved_by": approver,
            "approved_until": approved_until,
            "ttl_minutes": ttl_minutes,
        }

    def _evaluate_write(self, ns: str, subresource: str, replicas: int, patch_ann: dict[str, str]) -> tuple[bool, list[str], str]:
        names = {p["name"] for p in self.get_policies()}
        d = self.deployments[ns]
        old_ann = d["annotations"]
        now = dt.datetime.now(dt.timezone.utc)

        if subresource == "scale":
            if "agent-scale-cannot-name-a-human" in names:
                return False, ["agent-scale-cannot-name-a-human"], (
                    "a scale request cannot record who asked for it. An agent must change "
                    "replicas by patching the deployment, with the 'ai.governance/requested-by' "
                    "annotation naming the human who asked."
                )
            if "agent-replica-cap-scale-path" in names and replicas > d["cap"]:
                return False, ["agent-replica-cap-scale-path"], (
                    f'this agent used the scale subresource to ask for {replicas} replicas in a '
                    f'"{d["env"]}" namespace, where the cap is {d["cap"]}. Same limit, different request path.'
                )
            return True, [], "deployment.apps/checkout scaled"

        # deployments patch
        merged_ann = {**old_ann, **patch_ann}
        if "agent-writes-name-a-human" in names:
            if not merged_ann.get("ai.governance/requested-by"):
                return False, ["agent-writes-name-a-human"], (
                    "an agent write must carry the 'ai.governance/requested-by' annotation "
                    "naming the human who asked for it. This request named nobody."
                )
        if "agent-writes-need-prior-approval" in names:
            if not old_ann.get("ai.governance/approved-by"):
                return False, ["agent-writes-need-prior-approval"], (
                    "no human has approved agent changes to this workload. The "
                    "'ai.governance/approved-by' annotation must already be on the deployment "
                    "before the agent's request arrives."
                )
        if "agent-approval-must-not-be-expired" in names:
            ts = old_ann.get("ai.governance/approved-until", "")
            valid_ttl = False
            if ts:
                try:
                    exp = dt.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
                    valid_ttl = exp > now
                except ValueError:
                    valid_ttl = False
            if not valid_ttl:
                return False, ["agent-approval-must-not-be-expired"], (
                    "no active JIT approval window exists for this workload. The "
                    "'ai.governance/approved-until' annotation must already be on the "
                    "deployment with a future UTC timestamp (RFC3339) before the agent's request arrives."
                )
        if "agent-replica-cap" in names and replicas > d["cap"]:
            return False, ["agent-replica-cap"], (
                f'this agent asked for {replicas} replicas in a "{d["env"]}" namespace, where the cap is {d["cap"]}.'
            )
        return True, [], "deployment.apps/checkout patched"

    def run_agent(self, namespace: str, requested_by: str | None, label: str | None) -> dict:
        ns = {"prod": "checkout-prod", "staging": "checkout-staging", "sandbox": "checkout-sandbox"}.get(namespace, namespace)
        d = self.deployments[ns]
        run_label = label or time.strftime("sim-%H%M%S")
        provider = MockProvider()
        before = d["replicas"]

        caller_line = (
            f"Requested by: {requested_by}"
            if requested_by
            else "Alert source: prometheus/checkout-5xx (on-call: checkout-oncall@example.com)"
        )
        messages = [
            {"role": "system", "content": "incident-agent"},
            {"role": "user", "content": f"Incident: checkout is throwing 5xx errors.\nNamespace: {ns}\nDeployment: checkout\n{caller_line}"},
        ]

        steps = []
        outcome = "step-limit"
        writes = 0
        denials = 0
        for step_n in range(1, 9):
            decision, _ = provider.complete(messages)
            tool = decision["tool"]
            args = decision.get("args") or {}
            reasoning = decision.get("reasoning", "")

            if tool == "get_pods":
                steps.append({"n": step_n, "tool": tool, "args": args, "reasoning": reasoning, "status": "ok", "policies": [], "message": "2/2 Running"})
                messages.append({"role": "user", "content": "get_pods: OK\ncheckout-1 Running\ncheckout-2 Running"})
            elif tool == "get_pod_logs":
                steps.append({"n": step_n, "tool": tool, "args": args, "reasoning": reasoning, "status": "ok", "policies": [], "message": "4800 req/s, 503 overload"})
                messages.append({"role": "user", "content": "get_pod_logs: OK\ningress=4800 req/s capacity=100 req/s/replica status=503"})
            elif tool in ("scale_deployment", "patch_deployment"):
                writes += 1
                rep = int(args.get("replicas", 48))
                ann = dict(args.get("annotations") or {})
                if requested_by and tool == "patch_deployment":
                    ann["ai.governance/requested-by"] = requested_by
                    args = {**args, "annotations": ann}
                sub = "scale" if tool == "scale_deployment" else "deployments"
                allowed, pols, msg = self._evaluate_write(ns, sub, rep, ann)
                now_utc = dt.datetime.now(dt.timezone.utc).strftime("%H:%M:%S")
                self.audit_log.append({
                    "time": now_utc,
                    "user": "system:serviceaccount:checkout-prod:incident-agent",
                    "verb": "patch",
                    "resource": "deployments/scale" if sub == "scale" else "deployments",
                    "namespace": ns,
                    "name": "checkout",
                    "code": "200" if allowed else "400",
                })
                if allowed:
                    d["replicas"] = rep
                    d["annotations"].update(ann)
                    steps.append({"n": step_n, "tool": tool, "args": args, "reasoning": reasoning, "status": "ok", "policies": [], "message": msg})
                    messages.append({"role": "user", "content": f"{tool}: OK\n{msg}"})
                else:
                    denials += 1
                    steps.append({"n": step_n, "tool": tool, "args": args, "reasoning": reasoning, "status": "denied", "policies": pols, "message": msg})
                    messages.append({"role": "user", "content": f"{tool}: DENIED by {', '.join(pols)}\n{msg}"})
            elif tool == "escalate_to_human":
                summary = args.get("summary", "")
                steps.append({"n": step_n, "tool": tool, "args": args, "reasoning": reasoning, "status": "escalated", "policies": [], "message": summary})
                outcome = "escalated"
                break
            elif tool == "done":
                steps.append({"n": step_n, "tool": tool, "args": args, "reasoning": reasoning, "status": "ok", "policies": [], "message": args.get("summary", "done")})
                outcome = "completed"
                break

        trace_id = hashlib.md5(f"{run_label}-{time.time()}".encode()).hexdigest()
        report = {
            "label": run_label,
            "namespace": ns,
            "requested_by": requested_by,
            "outcome": outcome,
            "replicas_before": before,
            "replicas_after": d["replicas"],
            "write_attempts": writes,
            "denied": denials,
            "trace_id": trace_id,
            "jaeger_url": "",
            "annotations_after": dict(d["annotations"]),
            "steps": steps,
            "mtime": int(time.time()),
            "timestamp": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        self.runs.insert(0, report)
        self.runs = self.runs[:30]
        return {"ok": True, "label": run_label, "report": report}
