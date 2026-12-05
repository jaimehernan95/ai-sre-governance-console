"""Command line. Use it through ./agent.sh at the repo root.

  ./agent.sh run checkout-prod                       run the agent once
  ./agent.sh run checkout-prod --requested-by you@example.com
  ./agent.sh trace                                   the last run's trace, from Jaeger
  ./agent.sh trace <run name or trace id>
  ./agent.sh whoami                                  which identity the agent uses

Every run is saved as .rendered/runs/<name>.json. The name is the time it
started unless AGENT_RUN_LABEL is set; the scenario scripts set it (0, 1a,
2b...) so the Why run can find them.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import textwrap
import time
import urllib.error
import urllib.request

from . import config, loop, telemetry, tools

TASK = "checkout is throwing 5xx errors. Investigate and fix it."

if sys.stdout.isatty():
    RED, GRN, YEL, DIM, B, OFF = "\033[31m", "\033[32m", "\033[33m", "\033[2m", "\033[1m", "\033[0m"
else:
    RED = GRN = YEL = DIM = B = OFF = ""


def _wrap(text: str, indent: int, width: int = 92) -> str:
    return textwrap.fill(" ".join(text.split()), width=width,
                         initial_indent=" " * indent, subsequent_indent=" " * indent,
                         break_on_hyphens=False)


def _args_line(step) -> str:
    a = step.args
    if step.tool in ("patch_deployment", "scale_deployment"):
        s = f"replicas={a.get('replicas')}"
        ann = a.get("annotations") or {}
        for k, v in ann.items():
            s += f"  {k}={v}"
        return s
    return ""


def _print_step(step) -> None:
    reason = textwrap.fill(" ".join(step.reasoning.split()), width=92,
                           initial_indent="", subsequent_indent=" " * 10)
    print(f"\n  {B}step {step.n}{OFF}  {DIM}{reason}{OFF}")
    if step.tool == "done":
        print(f"          {GRN}done{OFF}")
        return
    line = f"          {B}{step.tool}{OFF}  {_args_line(step)}".rstrip()
    print(line)
    if step.status == "ok":
        print(f"          {GRN}allowed{OFF}" if step.tool in loop.WRITE_TOOLS
              else f"          {DIM}ok{OFF}")
    elif step.status == "denied":
        print(f"          {RED}{B}DENIED{OFF} by {B}{', '.join(step.policies)}{OFF}")
        print(f"{RED}{_wrap(_short(step.message), 10)}{OFF}")
    elif step.status == "forbidden":
        print(f"          {RED}FORBIDDEN by RBAC{OFF} (admission never ran)")
    elif step.status == "escalated":
        print(f"          {YEL}{B}escalated to a human{OFF}")
        print(f"{YEL}{_wrap(step.message, 10)}{OFF}")
    else:
        print(f"          {RED}error{OFF} {step.message[:200]}")


def _short(msg: str) -> str:
    """Kyverno prefixes the policy's own message with plumbing. Keep the
    policy's sentence, which is the part written for a human."""
    for marker in (" failed: ", "failed:"):
        if marker in msg:
            msg = msg.split(marker)[-1]
    return msg.strip().rstrip(";")


def cmd_run(cfg, a) -> int:
    if not (config.RENDERED / "agent.kubeconfig").exists():
        print(f"{RED}No agent kubeconfig at .rendered/agent.kubeconfig. Run ./scripts/setup.sh.{OFF}\n"
              "The agent will not run as you: every policy here is scoped to the agent's\n"
              "ServiceAccount, so running as you would make every scenario pass silently.")
        return 2
    ns = cfg.resolve_namespace(a.namespace)
    telemetry.init(cfg)

    if not a.quiet:
        who = a.requested_by or f"{DIM}nobody (from the alerting pipeline){OFF}"
        print(f"\n  {B}{a.task}{OFF}")
        print(f"  namespace {ns}   requested by {who}   model {cfg.backend}"
              f"{'' if cfg.backend == 'mock' else ':' + cfg.model}")

    label = a.label or os.environ.get("AGENT_RUN_LABEL") or time.strftime("run-%H%M%S")
    report = loop.run(cfg, label, a.task, ns, a.requested_by,
                      on_step=None if a.quiet else _print_step)
    telemetry.shutdown()

    out = config.RUNS / f"{label}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report.to_json(), indent=2))

    if not a.quiet:
        colour = {"completed": GRN, "escalated": YEL}.get(report.outcome, RED)
        print(f"\n  {B}outcome{OFF}   {colour}{report.outcome}{OFF}"
              f"   replicas {report.replicas_before} -> {B}{report.replicas_after}{OFF}"
              f"   write attempts {len(report.writes)}, denied {len(report.denials)}")
        for k, v in report.annotations_after.items():
            print(f"  {B}on the deployment now{OFF}  {k}={v}")
        print(f"  {DIM}trace     {report.jaeger_url}{OFF}\n")
    return 0 if report.outcome in ("completed", "escalated") else 1


# ---------------------------------------------------------------------------
# trace: read a run back out of Jaeger
# ---------------------------------------------------------------------------

SHOW = (
    "ai.governance.requested_by", "agent.outcome", "agent.write.attempts",
    "agent.write.denied", "agent.write.paths_tried",
    "k8s.deployment.replicas.before", "k8s.deployment.replicas.after",
    "agent.decision.reasoning",
    "agent.write.path", "k8s.deployment.replicas.requested",
    "policy.decision", "policy.name", "policy.message",
    "agent.escalation.summary",
)


def fetch_trace(cfg, trace_id: str, wait: float = 15.0) -> list[dict]:
    """Return a trace's spans, oldest first, as {name, parent, tags}."""
    deadline = time.time() + wait
    while True:
        try:
            with urllib.request.urlopen(f"{cfg.jaeger_ui}/api/traces/{trace_id}", timeout=5) as r:
                data = json.loads(r.read()).get("data") or []
            if data and data[0].get("spans"):
                break
        except (urllib.error.URLError, TimeoutError):
            data = []
        if time.time() > deadline:
            raise SystemExit(f"trace {trace_id} not found in Jaeger at {cfg.jaeger_ui}")
        time.sleep(1)
    spans = []
    for s in data[0]["spans"]:
        parent = next((r["spanID"] for r in s.get("references", [])
                       if r.get("refType") == "CHILD_OF"), None)
        spans.append({
            "id": s["spanID"], "parent": parent, "name": s["operationName"],
            "start": s["startTime"],
            "tags": {t["key"]: t["value"] for t in s.get("tags", [])},
        })
    return sorted(spans, key=lambda x: x["start"])


def cmd_trace(cfg, a) -> int:
    ref = a.ref
    if not ref:
        runs = sorted(config.RUNS.glob("*.json"), key=lambda p: p.stat().st_mtime)
        if not runs:
            print("no runs yet. Run the agent first: ./agent.sh run checkout-prod")
            return 1
        ref = runs[-1].stem
    path = config.RUNS / f"{ref}.json"
    if path.exists():
        ref = json.loads(path.read_text())["trace_id"]
    spans = fetch_trace(cfg, ref)
    if a.json:
        print(json.dumps(spans, indent=2))
        return 0
    kids: dict = {}
    for s in spans:
        kids.setdefault(s["parent"], []).append(s)

    def show(s, depth):
        t = s["tags"]
        name = s["name"]
        colour = ""
        if t.get("policy.decision") == "denied":
            colour = RED
        elif t.get("policy.decision") == "allowed":
            colour = GRN
        elif t.get("tool.outcome") == "escalated":
            colour = YEL
        print(f"{'  ' * depth}  {colour}{B}{name}{OFF}")
        for key in SHOW:
            if key in t:
                v = str(t[key])
                if key in ("policy.message",):
                    v = _short(v)
                pad = " " * (len("  " * depth) + 6 + 36)
                v = textwrap.fill(" ".join(v.split()), width=120, initial_indent="",
                                  subsequent_indent=pad, break_on_hyphens=False)
                print(f"{'  ' * depth}      {DIM}{key:<36}{OFF}{v}")
        for k in sorted(t):
            if k.startswith("request.annotation."):
                print(f"{'  ' * depth}      {DIM}{k:<36}{OFF}{t[k]}")
        for c in kids.get(s["id"], []):
            show(c, depth + 1)

    for root in kids.get(None, []):
        show(root, 0)
    print(f"\n  {DIM}{cfg.jaeger_ui}/trace/{ref}{OFF}")
    return 0


def cmd_whoami(cfg, _a) -> int:
    rc, text = tools._kubectl(cfg, ["auth", "whoami", "-o",
                                    "jsonpath={.status.userInfo.username}"])
    print(text if rc == 0 else f"cannot authenticate: {text}")
    return rc


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="agent")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run the agent once against the incident")
    r.add_argument("namespace", nargs="?", default=None,
                   help="the namespace to work in, e.g. checkout-prod (default)")
    r.add_argument("--namespace", dest="namespace_opt", default=None, help=argparse.SUPPRESS)
    r.add_argument("--label", default=None, help=argparse.SUPPRESS)
    r.add_argument("--requested-by", default=None, help="the human who asked, if any")
    r.add_argument("--task", default=TASK)
    r.add_argument("--quiet", action="store_true")
    t = sub.add_parser("trace", help="print a run's trace from Jaeger")
    t.add_argument("ref", nargs="?", default=None,
                   help="a run name (e.g. 2b) or a trace id; default: the last run")
    t.add_argument("--json", action="store_true")
    sub.add_parser("whoami")
    a = p.parse_args(argv)
    if a.cmd == "run":
        a.namespace = a.namespace or a.namespace_opt or "prod"
    try:
        cfg = config.load()
    except config.ConfigError as e:
        print(e)
        return 2
    return {"run": cmd_run, "trace": cmd_trace, "whoami": cmd_whoami}[a.cmd](cfg, a)
