# Running on a cluster you already have

Set two lines in `.env`:

```
CLUSTER_PROVIDER=existing
CLUSTER_CONTEXT=<your kubectl context>
```

`CLUSTER_CONTEXT` is required, so nothing in this repo can act on whichever
cluster your kubeconfig happens to point at.

Then `./scripts/setup.sh` as usual. On an existing cluster it:

- installs Kyverno 1.20 only if Kyverno is absent. If an older Kyverno is
  installed it stops and tells you, rather than upgrading a component you
  may depend on
- creates three namespaces, the `checkout` deployment in each, the agent's
  ServiceAccount and a ClusterRole, all labelled
  `app.kubernetes.io/part-of=governing-agents-demo`
- deploys Jaeger into `observability`

Jaeger is not on localhost, so keep this running in another terminal:

```bash
./scripts/port-forward.sh
```

`./scripts/teardown.sh` removes only what carries that label, and removes
Kyverno only if this repo installed it.

## Audit logging

The kind cluster this repo creates has API server audit logging switched on
(see `cluster/kind-config.yaml` and `cluster/audit-policy.yaml`). On your own
cluster that is configured by whoever runs the API server, so
`scripts/audit-log.sh` and the audit checks in `verify.sh` are skipped.

On k3s, for example, the equivalent is:

```
--kube-apiserver-arg=audit-policy-file=/etc/rancher/k3s/audit-policy.yaml
--kube-apiserver-arg=audit-log-path=/var/log/kubernetes/audit.log
```

with `cluster/audit-policy.yaml` (rendered) copied to that path.

## Kubernetes version

The policies need Kyverno 1.20 or newer. The demo was built and verified on
Kubernetes 1.34. setup.sh pins a kubectl matching `KUBECTL_VERSION` into
`.bin/`; set that in `.env` to your server's version.
