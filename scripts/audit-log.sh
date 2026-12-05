#!/usr/bin/env bash
# What the cluster itself recorded about writes to the checkout deployments.
#
#   ./scripts/audit-log.sh            the last 5 entries since the last reset
#   ./scripts/audit-log.sh 20         the last 20 since the last reset
#   ./scripts/audit-log.sh 20 all     the last 20, ignoring resets
#
# This is the API server's audit log, not the agent's account. It is the
# record you would actually have after an incident.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"
load_env
N="${1:-5}"
case "${2:-}" in
  all) SINCE="" ;;
  "")  SINCE="$(cat "${RENDERED}/last-reset" 2>/dev/null || true)" ;;
  *)   SINCE="$2" ;;
esac
[ "$CLUSTER_PROVIDER" = "kind" ] || die "this reads the audit log from the kind node. On your own
cluster, audit logging is configured by whoever runs the API server; see docs/existing-cluster.md."
docker exec "${CLUSTER_NAME}-control-plane" cat /var/log/kubernetes/audit.log 2>/dev/null \
  | python3 -c '
import json, sys
rows = []
for line in sys.stdin:
    try: e = json.loads(line)
    except ValueError: continue
    if e.get("stage") != "ResponseComplete": continue
    if sys.argv[2] and e.get("requestReceivedTimestamp","") < sys.argv[2]: continue
    o = e.get("objectRef", {})
    res = o.get("resource", "") + ("/" + o["subresource"] if o.get("subresource") else "")
    rows.append((e.get("requestReceivedTimestamp","")[11:19], e["user"]["username"],
                 e["verb"], res, o.get("namespace",""), o.get("name",""),
                 e.get("responseStatus",{}).get("code","")))
n = int(sys.argv[1])
if not rows:
    print("  no entries yet"); sys.exit()
print("  {:<9} {:<52} {:<6} {:<18} {:<17} {:<9} {}".format("time","user","verb","resource","namespace","name","code"))
for r in rows[-n:]:
    print("  {:<9} {:<52} {:<6} {:<18} {:<17} {:<9} {}".format(*r))
' "$N" "$SINCE"
