"""Tracing, and the attributes that make a trace worth reading.

A refused request leaves nothing behind in the cluster: nothing was written,
so unless the attempt was recorded somewhere there is nothing to look at
afterwards. Every attempt the agent makes gets its own span here, allowed or
not, so the trace shows the whole route the agent took: what it read, what it
decided, what it tried, which rule stopped it, and what it tried next.

Be clear about what that is. The agent emits these spans itself. A trace is
the agent's own account of what it did, recorded as it did it. It is useful
and it is not independent evidence; the audit log is the cluster's account.

The gen_ai.* names follow the OpenTelemetry GenAI semantic conventions, which
cut their first standalone release, v0.1.0, on 21 November 2026. Expect them
to change, and pin what you build against. The ai.governance.*, policy.* and
agent.* names are this repo's own.
"""
from __future__ import annotations

import logging

import contextlib
from typing import Iterator

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
)
from opentelemetry.trace import Status, StatusCode

SERVICE_NAME = "incident-agent"
AGENT_NAME = "incident-agent"
_tracer: trace.Tracer | None = None


# A transient OTLP export failure (a stale keep-alive socket Jaeger has already
# closed) makes OpenTelemetry log a full stack trace. The spans retry and land
# anyway, but a 40-line traceback across a live demo is worse than the problem.
# Keep the errors, lose the stack: span-export noise stays off the screen.
for _n in (
    "opentelemetry.sdk.trace.export",
    "opentelemetry.exporter.otlp.proto.http.trace_exporter",
):
    logging.getLogger(_n).setLevel(logging.CRITICAL)


def init(cfg) -> trace.Tracer:
    global _tracer
    if _tracer is not None:
        return _tracer
    provider = TracerProvider(
        resource=Resource.create({
            "service.name": SERVICE_NAME,
            "service.version": "1.0.0",
            "deployment.environment.name": "demo",
        })
    )
    if cfg.otlp_endpoint:
        provider.add_span_processor(BatchSpanProcessor(
            OTLPSpanExporter(endpoint=f"{cfg.otlp_endpoint}/v1/traces", timeout=5)
        ))
    if cfg.console_spans or not cfg.otlp_endpoint:
        provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
    trace.set_tracer_provider(provider)
    _tracer = trace.get_tracer(SERVICE_NAME)
    return _tracer


def tracer() -> trace.Tracer:
    if _tracer is None:
        raise RuntimeError("telemetry.init() has not been called")
    return _tracer


def shutdown() -> None:
    """Flush before exit, or a short-lived CLI exits before anything is sent."""
    provider = trace.get_tracer_provider()
    if hasattr(provider, "shutdown"):
        provider.shutdown()


def trace_id_of(span: trace.Span) -> str:
    ctx = span.get_span_context()
    return format(ctx.trace_id, "032x") if ctx.trace_id else ""


def error(span: trace.Span, msg: str) -> None:
    span.set_status(Status(StatusCode.ERROR, msg))


@contextlib.contextmanager
def agent_span(label: str, task: str, requested_by: str | None,
               namespace: str) -> Iterator[trace.Span]:
    """One run, from the request to the outcome. The human who asked, or the
    fact that nobody did, sits at the top of the trace."""
    with tracer().start_as_current_span(f"invoke_agent {AGENT_NAME}") as span:
        span.set_attribute("gen_ai.operation.name", "invoke_agent")
        span.set_attribute("gen_ai.agent.name", AGENT_NAME)
        span.set_attribute("demo.run", label)
        span.set_attribute("agent.task", task)
        span.set_attribute("k8s.namespace.name", namespace)
        span.set_attribute("ai.governance.requested_by", requested_by or "(nobody)")
        yield span


@contextlib.contextmanager
def model_span(model: str, provider: str, step: int) -> Iterator[trace.Span]:
    """One model call. The model's decision and its stated reason go on this
    span, so the trace shows what it said it was doing before it did it."""
    with tracer().start_as_current_span(f"chat {model}") as span:
        span.set_attribute("gen_ai.operation.name", "chat")
        span.set_attribute("gen_ai.provider.name", provider)
        span.set_attribute("gen_ai.request.model", model)
        span.set_attribute("agent.step", step)
        yield span


@contextlib.contextmanager
def tool_span(name: str, step: int) -> Iterator[trace.Span]:
    with tracer().start_as_current_span(f"execute_tool {name}") as span:
        span.set_attribute("gen_ai.operation.name", "execute_tool")
        span.set_attribute("gen_ai.tool.name", name)
        span.set_attribute("gen_ai.tool.type", "function")
        span.set_attribute("agent.step", step)
        yield span
