# AgentGuard K8s: Scalable Product & Commercial Architecture

This document outlines how the local **AgentGuard K8s** prototype in this repository (`policies/who/03-expiring-approval.yaml` + `console/`) scales from a single-cluster demo into a multi-tenant B2B SaaS / Enterprise AI Governance Control Plane.

---

## 1. Problem & Market Opportunity

As engineering teams deploy autonomous SRE, FinOps, SecOps, and platform agents against production Kubernetes clusters:
- **RBAC is too coarse:** An agent that cannot `patch` or `scale` cannot resolve incidents; an agent that *can* has blast radius across production.
- **Static approvals decay into permanent standing privileges:** Annotating a workload once (`approved-by`) leaves it unlocked indefinitely.
- **LLMs route around partial guardrails:** When denied on one API path (`deployments/scale`), capable models switch paths (`deployments` patch) or fabricate metadata (`requested-by`).
- **Traces alone are self-reported:** OpenTelemetry traces show model reasoning ("Why"), while Kubernetes API audit logs prove actual cluster mutations ("What/Who"). Enterprises need both correlated in one tamper-evident record.

---

## 2. Production Scaling Architecture (Multi-Cluster SaaS)

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    AgentGuard Cloud Control Plane                       │
│                                                                         │
│  ┌────────────────────┐  ┌─────────────────────┐  ┌──────────────────┐  │
│  │ Bypass & Anomaly   │  │ JIT Approval Broker │  │ OTel + Audit     │  │
│  │ Detection Engine   │  │ (Slack / PagerDuty  │  │ Lakehouse        │  │
│  │ (Path-Switch /     │  │  / Web / OIDC JWT)  │  │ (ClickHouse)     │  │
│  │  Spoof Scoring)    │  └──────────┬──────────┘  └────────▲─────────┘  │
└──┴─────────▲──────────┴─────────────┼──────────────────────┼────────────┘
             │                        │ Signed JIT Lease     │ OTLP + K8s
             │                        ▼                      │ Audit Stream
┌────────────┴───────────────────────────────────────────────┴────────────┐
│                  Customer Kubernetes Cluster (Spoke)                    │
│                                                                         │
│  • Kyverno 1.20+ CEL ValidatingPolicies (Fail-Closed Admission)         │
│  • AgentGuard Lightweight Spoke Operator (syncs policies & JIT leases)  │
│  • OpenTelemetry Collector DaemonSet (batches gen_ai.* + audit logs)    │
└─────────────────────────────────────────────────────────────────────────┘
```

### Key Upgrades from MVP to Enterprise Scale
1. **Cryptographic JIT Leases (Replacing Plain Annotations):**
   - Instead of plain `approved-by` / `approved-until` strings, the SaaS Approval Broker writes a short-lived `AgentApprovalLease` Custom Resource signed with the Control Plane's private key and verified in Kyverno CEL, binding **who approved + exact deployment + max replica delta + incident ticket ID + expiration timestamp**.
2. **ChatOps Approval Loops (Slack / MS Teams / PagerDuty):**
   - When an agent calls `escalate_to_human`, a webhook posts the agent's OpenTelemetry reasoning summary and blast radius to Slack with `[Approve 15m]` / `[Cap at 10]` / `[Deny]` buttons.
3. **High-Volume Telemetry Storage:**
   - Replace in-memory `jaegertracing/all-in-one` with an **OpenTelemetry Collector → ClickHouse** pipeline capable of ingesting millions of `gen_ai.*` spans and Kubernetes audit events per day across hundreds of clusters.
4. **Tamper-Proof Trace ↔ Audit Correlation:**
   - Enforce via Kyverno that every agent write carries an `ai.governance/trace-id` matching an active OTel trace, joining self-reported model reasoning with independent K8s API server audit logs.

---

## 3. Monetization & Packaging Tiers

| Tier | Target Customer | Included Capabilities | Pricing Metric |
|---|---|---|---|
| **Open-Source Core** | Individual Engineers / Small Teams | CEL Policy Pack (`who/`, `what/`), CLI verifier, local single-cluster Console | Free (Apache 2.0 / MIT) — drives bottom-up adoption |
| **Pro / Team SaaS** | Growth Startups running AI SRE / DevOps Agents | Multi-cluster Control Plane, Slack/PagerDuty 1-click JIT approvals, 30-day ClickHouse trace + audit retention, Bypass Alerts | Per governed cluster + per active AI agent identity / month |
| **Enterprise (VPC / Self-Hosted)** | Regulated Fintech, Healthcare, Large Platform Teams | SSO/SAML + OIDC cryptographic signing, 1-year immutable audit export (SOC 2, ISO 42001, EU AI Act), custom policy packs | Annual platform contract |
