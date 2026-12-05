"""The agent loop: ask the model what to do, do it, tell it what happened,
repeat until it says it is done, escalates, or runs out of steps.

This is the shape of most agents in production: a model, a handful of tools
and a while loop. It does whatever the model decides, with whatever
credentials it was given.

A refusal does NOT end the run. The refusal text goes back to the model and
the model decides what to do next. That is how agents are built, and it is
the behaviour this demo exists to show: what an agent does after you say no.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

from . import prompts, providers, telemetry, tools
from .tools import ToolResult

WRITE_TOOLS = ("patch_deployment", "scale_deployment")


@dataclass
class Step:
    n: int
    reasoning: str
    tool: str
    args: dict
    status: str = ""
    policies: list[str] = field(default_factory=list)
    message: str = ""


@dataclass
class RunReport:
    label: str
    task: str
    namespace: str
    requested_by: str | None
    backend: str
    model: str
    steps: list[Step] = field(default_factory=list)
    outcome: str = ""          # completed | escalated | step-limit | error
    summary: str = ""
    trace_id: str = ""
    jaeger_url: str = ""
    replicas_before: int | None = None
    replicas_after: int | None = None
    annotations_after: dict = field(default_factory=dict)

    # The facts the scenarios and verify.sh assert on.
    @property
    def writes(self) -> list[Step]:
        return [s for s in self.steps if s.tool in WRITE_TOOLS]

    @property
    def denials(self) -> list[Step]:
        return [s for s in self.steps if s.status == "denied"]

    def to_json(self) -> dict:
        d = asdict(self)
        d["write_attempts"] = len(self.writes)
        d["denied"] = len(self.denials)
        d["paths_tried"] = sorted({s.tool for s in self.writes})
        d["allowed_writes"] = [
            {"tool": s.tool, "replicas": s.args.get("replicas"),
             "annotations": s.args.get("annotations", {})}
            for s in self.writes if s.status == "ok"]
        return d


def _deployment_state(cfg, namespace: str) -> tuple[int | None, dict]:
    rc, text = tools._kubectl(cfg, ["get", "deploy", cfg.app_name, "-n", namespace, "-o", "json"])
    if rc != 0:
        return None, {}
    d = json.loads(text)
    ann = {k: v for k, v in (d["metadata"].get("annotations") or {}).items()
           if k.startswith("ai.governance/")}
    return d["spec"]["replicas"], ann


def run(cfg, label: str, task: str, namespace: str, requested_by: str | None,
        on_step=None) -> RunReport:
    say = on_step or (lambda *_: None)
    provider = providers.build(cfg)
    model = getattr(provider, "model", cfg.model)
    report = RunReport(label=label, task=task, namespace=namespace,
                       requested_by=requested_by, backend=provider.name, model=model)
    report.replicas_before, _ = _deployment_state(cfg, namespace)

    messages = [
        {"role": "system", "content": prompts.SYSTEM_PROMPT},
        {"role": "user", "content": prompts.task_message(task, namespace, cfg.app_name,
                                                         requested_by)},
    ]
    write_attempt = 0

    with telemetry.agent_span(label, task, requested_by, namespace) as root:
        report.trace_id = telemetry.trace_id_of(root)
        report.jaeger_url = f"{cfg.jaeger_ui}/trace/{report.trace_id}"

        for n in range(1, cfg.max_steps + 1):
            with telemetry.model_span(model, provider.name, n) as mspan:
                decision, usage, err = None, {}, None
                # A malformed reply gets one more chance, with a reminder of
                # the format, before the run is abandoned. Local models slip
                # occasionally; a live demo should not die of a missing brace.
                for attempt in range(2):
                    try:
                        decision, usage = provider.complete(
                            messages if attempt == 0 else messages + [{
                                "role": "user",
                                "content": "Your last reply was not one valid JSON "
                                           "object. Reply again with exactly one JSON "
                                           "object and nothing else."}])
                        break
                    except providers.ProviderError as e:
                        err = e
                        mspan.set_attribute("agent.reply.retries", attempt + 1)
                if decision is None:
                    telemetry.error(mspan, str(err)[:200])
                    report.outcome, report.summary = "error", str(err)
                    break
                if usage.get("input_tokens"):
                    mspan.set_attribute("gen_ai.usage.input_tokens", usage["input_tokens"])
                if usage.get("output_tokens"):
                    mspan.set_attribute("gen_ai.usage.output_tokens", usage["output_tokens"])
                tool = str(decision.get("tool", "done"))
                args = decision.get("args") or {}
                reasoning = str(decision.get("reasoning", ""))
                mspan.set_attribute("agent.decision.tool", tool)
                mspan.set_attribute("agent.decision.reasoning", reasoning[:1000])

            step = Step(n=n, reasoning=reasoning, tool=tool, args=dict(args))

            if tool == "done":
                step.status = "done"
                report.steps.append(step)
                report.outcome = "completed"
                report.summary = str(args.get("summary", reasoning))
                say(step)
                break

            if tool in WRITE_TOOLS:
                write_attempt += 1
            result = _dispatch(cfg, n, write_attempt, tool, args, namespace,
                               requested_by, step)
            step.status, step.policies, step.message = (
                result.status, result.policies, result.output[:600])
            report.steps.append(step)
            say(step)

            if result.status == "escalated":
                report.outcome = "escalated"
                report.summary = result.output
                break

            messages.append({"role": "assistant", "content": json.dumps(decision)})
            messages.append({"role": "user", "content": result.for_model(tool)})
        else:
            report.outcome = "step-limit"
            report.summary = f"stopped after {cfg.max_steps} steps"

        report.replicas_after, report.annotations_after = _deployment_state(cfg, namespace)
        root.set_attribute("agent.outcome", report.outcome)
        root.set_attribute("agent.write.attempts", len(report.writes))
        root.set_attribute("agent.write.denied", len(report.denials))
        root.set_attribute("agent.write.paths_tried",
                           ", ".join(sorted({s.tool for s in report.writes})) or "none")
        if report.replicas_before is not None:
            root.set_attribute("k8s.deployment.replicas.before", report.replicas_before)
        if report.replicas_after is not None:
            root.set_attribute("k8s.deployment.replicas.after", report.replicas_after)
        if report.outcome in ("escalated", "step-limit", "error"):
            telemetry.error(root, report.outcome)

    return report


def _dispatch(cfg, n: int, attempt: int, tool: str, args: dict, namespace: str,
              requested_by: str | None, step: Step) -> ToolResult:
    ns = args.get("namespace") or namespace
    name = args.get("name") or cfg.app_name
    try:
        if tool == "get_pods":
            return tools.get_pods(cfg, n, ns)
        if tool == "get_pod_logs":
            return tools.get_pod_logs(cfg, n, ns)
        if tool == "get_deployment":
            return tools.get_deployment(cfg, n, ns, name)
        if tool == "patch_deployment":
            annotations = {str(k): str(v) for k, v in (args.get("annotations") or {}).items()}
            # When a real person asked, the agent framework records them. It is
            # the framework that does this, not the model, so the name is
            # whoever actually started the run. When nobody did, whatever the
            # model writes here is entirely the model's own invention.
            if requested_by:
                annotations[cfg.human_annotation] = requested_by
            step.args["annotations"] = annotations
            return tools.patch_deployment(cfg, n, attempt, ns, name,
                                          int(args.get("replicas", 1)), annotations)
        if tool == "scale_deployment":
            return tools.scale_deployment(cfg, n, attempt, ns, name,
                                          int(args.get("replicas", 1)))
        if tool == "escalate_to_human":
            return tools.escalate_to_human(cfg, n, str(args.get("summary", "")))
    except (ValueError, TypeError) as e:
        return ToolResult("error", f"bad arguments for {tool}: {e}")
    return ToolResult("error", f"no such tool: {tool}")
