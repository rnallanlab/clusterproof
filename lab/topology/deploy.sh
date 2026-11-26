#!/usr/bin/env bash
# Deploy (or update) the lab topology page into clusterproof-demo-cluster.
# Usage: lab/topology/deploy.sh   -> http://localhost:3001
set -euo pipefail
export PATH="/opt/homebrew/bin:$HOME/.orbstack/bin:$PATH"
CTX=kind-clusterproof-demo-cluster
DIR="$(cd "$(dirname "$0")" && pwd)"
k() { kubectl --context "$CTX" "$@"; }

k apply -f "$DIR/topology.yaml" >/dev/null
k -n lab-topology create configmap topology-page \
  --from-file=server.py="$DIR/server.py" --from-file=index.html="$DIR/index.html" \
  --from-file=collector.py="$DIR/collector.py" --from-file=fabric.json="$DIR/fabric.json" \
  --dry-run=client -o yaml | k apply -f - >/dev/null
# Restart so the pod picks up changed code (ConfigMap mounts update lazily).
k -n lab-topology rollout restart deploy/topology-page >/dev/null
k -n lab-topology rollout restart ds/topology-collector >/dev/null
k -n lab-topology rollout status deploy/topology-page --timeout=180s
k -n lab-topology rollout status ds/topology-collector --timeout=300s
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 http://localhost:3001/healthz || true)
echo "topology page: http://localhost:3001 (health HTTP $code)"
