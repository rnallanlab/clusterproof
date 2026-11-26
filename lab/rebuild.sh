#!/usr/bin/env bash
# Rebuild clusterproof-demo-cluster from scratch: kind cluster -> Mokka mock H100s ->
# GPU Operator (real DCGM) -> cert-manager -> NVSentinel -> Prometheus/Grafana + dashboard.
# Takes ~15-20 min (images are downloaded again into the fresh nodes).
# Usage: lab/rebuild.sh            (from the repo root)
#        START_AT=4 lab/rebuild.sh   resume at step 4 on the existing cluster (after a timeout)
set -euo pipefail
export PATH="/opt/homebrew/bin:$HOME/.orbstack/bin:$PATH"

CLUSTER=clusterproof-demo-cluster
CTX="kind-$CLUSTER"
DIR="$(cd "$(dirname "$0")" && pwd)"
KIND_CONFIG="$DIR/kind-cluster.yaml"
NVML_MOCK_VERSION=0.7.0
MONITORING_CHART_VERSION=93.11.0
k() { kubectl --context "$CTX" "$@"; }
say() { echo "==> $(date +%T) $*"; }
fail() { echo "FAIL: $*" >&2; exit 1; }
START_AT="${START_AT:-1}"
step() { [[ "$1" -ge "$START_AT" ]]; }  # run step N only when N >= START_AT

if step 1; then
say "1/8 cluster: delete and create $CLUSTER"
kind delete cluster --name "$CLUSTER" >/dev/null 2>&1 || true
kind create cluster --name "$CLUSTER" --config "$KIND_CONFIG"
k wait --for=condition=Ready nodes --all --timeout=180s >/dev/null
fi

WORKERS=()  # (no mapfile: works with macOS's bash 3.2 too)
while IFS= read -r n; do [[ -n "$n" ]] && WORKERS+=("$n"); done < <(kind get nodes --name "$CLUSTER" | grep -v control-plane | sort)
say "workers: ${WORKERS[*]}"

if step 2; then
say "2/8 workers: persistent kernel log + GPU label"
for n in "${WORKERS[@]}"; do
  docker exec "$n" bash -c 'mkdir -p /etc/systemd/journald.conf.d && printf "[Journal]\nStorage=persistent\nReadKMsg=yes\n" > /etc/systemd/journald.conf.d/99-node-syslog.conf && systemctl restart systemd-journald && systemctl restart systemd-journal-flush'
  k label node "$n" nvml-mock-gpu=true --overwrite >/dev/null
done
fi

if step 3; then
say "3/8 Mokka nvml-mock $NVML_MOCK_VERSION: one release per GPU type (label lab.clusterproof/mock-gpu)"
for profile in $(k get nodes -l lab.clusterproof/mock-gpu -o jsonpath='{range .items[*]}{.metadata.labels.lab\.clusterproof/mock-gpu}{"\n"}{end}' | sort -u); do
  say "   nvml-mock-$profile on $(k get nodes -l lab.clusterproof/mock-gpu=$profile -o name | wc -l | tr -d ' ') node(s)"
  helm upgrade --install "nvml-mock-$profile" oci://ghcr.io/nvidia/k8s-test-infra/chart/nvml-mock --version "$NVML_MOCK_VERSION" \
    --kube-context "$CTX" --namespace mokka --create-namespace \
    --set gpu.profile="$profile" --set gpu.dynamicMetrics.enabled=true \
    --set-string "nodeSelector.lab\.clusterproof/mock-gpu=$profile" --set nodeAgent.kernelLog.enabled=true \
    $([[ -f "$DIR/values/mokka-values-$profile.yaml" ]] && echo "-f $DIR/values/mokka-values-$profile.yaml") \
    --wait --timeout 300s >/dev/null
done
k -n mokka get ds -o name | while read -r ds; do k -n mokka rollout status "$ds" --timeout=180s >/dev/null; done
fi

if step 4; then
say "4/8 GPU Operator, cert-manager, NVSentinel"
"$DIR/install-gpu-stack.sh"
fi

if step 5; then
say "5/8 Prometheus + Grafana (chart $MONITORING_CHART_VERSION)"
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
helm repo update prometheus-community >/dev/null
helm upgrade --install monitoring prometheus-community/kube-prometheus-stack --version "$MONITORING_CHART_VERSION" \
  --kube-context "$CTX" --namespace monitoring --create-namespace \
  -f "$DIR/values/monitoring-values.yaml" --wait --timeout 10m >/dev/null
k apply -f "$DIR/manifests/dcgm-servicemonitor.yaml" >/dev/null
python3 -I "$DIR/grafana/make-dashboard.py" | k apply -f - >/dev/null
fi

if step 6; then
say "6/8 sample GPU workload"
k apply -f "$DIR/manifests/sample-workload.yaml" >/dev/null
k rollout status deploy/gpu-sample-workload --timeout=180s >/dev/null
fi

if step 7; then
say "7/8 lab topology page (view only, http://localhost:3001)"
"$DIR/topology/deploy.sh" >/dev/null
fi

if step 8; then
say "8/8 checks"
"$DIR/verify.sh" || fail "a check did not pass (re-run verify.sh after a minute; Prometheus may still be starting)"
fi

say "done: Grafana http://localhost:3000 · topology http://localhost:3001"
