"""Reads .env and nothing else.

Everything configurable lives in .env. Values already set in the real
environment win, so one setting can be overridden for one command:

    LLM_BACKEND=openai .venv/bin/python -m agent run ...
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = REPO_ROOT / ".env"
RENDERED = REPO_ROOT / ".rendered"
RUNS = RENDERED / "runs"


class ConfigError(RuntimeError):
    pass


def load_env(path: Path = ENV_FILE) -> None:
    """Minimal .env loader. A key set twice is rejected rather than resolved,
    because the shell scripts and this loader would otherwise disagree about
    which one wins."""
    if not path.exists():
        return
    parsed: dict[str, str] = {}
    dupes: list[str] = []
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key in parsed:
            dupes.append(key)
        parsed[key] = value
    if dupes:
        raise ConfigError(
            f"{path} sets these more than once: {', '.join(sorted(set(dupes)))}. "
            "Keep one line for each."
        )
    for key, value in parsed.items():
        os.environ.setdefault(key, value)


def _bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "").strip() or default)
    except ValueError:
        return default


@dataclass(frozen=True)
class Config:
    kubectl: str
    kubeconfig: str
    ns_prod: str
    ns_staging: str
    ns_unlabelled: str
    app_name: str
    agent_sa: str
    human_annotation: str
    backend: str
    base_url: str
    model: str
    api_key: str
    thinking: bool
    timeout: int
    max_steps: int
    otlp_endpoint: str
    jaeger_ui: str
    console_spans: bool

    def resolve_namespace(self, ns: str) -> str:
        """Accept prod / staging / sandbox as shorthand."""
        return {
            "prod": self.ns_prod,
            "staging": self.ns_staging,
            "sandbox": self.ns_unlabelled,
            "unlabelled": self.ns_unlabelled,
        }.get(ns, ns)


def load(env_file: Path = ENV_FILE) -> Config:
    load_env(env_file)
    g = os.environ.get

    # The agent talks to the cluster as its own ServiceAccount, using the
    # kubeconfig setup.sh writes. Running without it would mean running as
    # you, and every policy here is scoped to the agent, so nothing would
    # ever be refused. main.py refuses to start in that state.
    agent_kubeconfig = RENDERED / "agent.kubeconfig"
    pinned = REPO_ROOT / ".bin" / "kubectl"

    return Config(
        kubectl=g("KUBECTL") or (str(pinned) if pinned.exists() else "kubectl"),
        kubeconfig=str(agent_kubeconfig),
        ns_prod=g("NS_PROD", "checkout-prod"),
        ns_staging=g("NS_STAGING", "checkout-staging"),
        ns_unlabelled=g("NS_UNLABELLED", "checkout-sandbox"),
        app_name=g("APP_NAME", "checkout"),
        agent_sa=g("AGENT_SA", "incident-agent"),
        human_annotation=g("HUMAN_ANNOTATION", "ai.governance/requested-by"),
        backend=g("LLM_BACKEND", "mock").strip().lower(),
        base_url=g("LLM_BASE_URL", "").rstrip("/"),
        model=g("LLM_MODEL", "mock-model") if g("LLM_BACKEND", "mock").strip().lower() != "mock" else "mock-model",
        api_key=g("LLM_API_KEY") or g("OPENAI_API_KEY", "") or "",
        thinking=_bool("LLM_THINKING", False),
        timeout=_int("LLM_TIMEOUT_SECONDS", 120),
        max_steps=_int("MAX_STEPS", 10),
        otlp_endpoint=(g("OTLP_ENDPOINT")
                       or f"http://localhost:{g('OTLP_HTTP_PORT', '4318')}").rstrip("/"),
        jaeger_ui=(g("JAEGER_UI_URL")
                   or f"http://localhost:{g('JAEGER_UI_PORT', '16686')}").rstrip("/"),
        console_spans=_bool("CONSOLE_SPANS", False),
    )
