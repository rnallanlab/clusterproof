#!/usr/bin/env bash
# Installs GPU Operator (real DCGM on Mokka's mock NVML), cert-manager and NVSentinel
# onto clusterproof-demo-cluster. Adapted from NVIDIA/k8s-test-infra docs/guides/nv-sentinel/run.sh.
# Prereq: nvml-mock already installed on the workers (namespace mokka).
set -euo pipefail
CTX=kind-clusterproof-demo-cluster
DIR="$(cd "$(dirname "$0")" && pwd)"
GPU_OPERATOR_VERSION=v26.7.3
CERT_MANAGER_VERSION=v1.19.1
NVSENTINEL_VERSION=v1.33.0
k() { kubectl --context "$CTX" "$@"; }
say() { echo "==> $(date +%T) $*"; }

say "GPU Operator $GPU_OPERATOR_VERSION (driver/toolkit off; standalone DCGM on)"
helm repo add nvidia https://helm.ngc.nvidia.com/nvidia >/dev/null 2>&1 || true
helm repo update nvidia >/dev/null
helm upgrade --install gpu-operator nvidia/gpu-operator --kube-context "$CTX" \
  --namespace gpu-operator --create-namespace --version "$GPU_OPERATOR_VERSION" \
  -f "$DIR/values/gpu-operator-values.yaml" --wait --timeout 20m
for i in $(seq 1 60); do
  a=$(k get node clusterproof-demo-cluster-worker -o 'jsonpath={.status.allocatable.nvidia\.com/gpu}' || true)
  [[ -n "$a" && "$a" != 0 ]] && { say "worker advertises nvidia.com/gpu=$a"; break; }; sleep 5
done

say "cert-manager $CERT_MANAGER_VERSION"
k get ns cert-manager >/dev/null 2>&1 || k apply -f "https://github.com/cert-manager/cert-manager/releases/download/${CERT_MANAGER_VERSION}/cert-manager.yaml" >/dev/null
k -n cert-manager wait --for=condition=Available deploy --all --timeout=600s

say "NVSentinel $NVSENTINEL_VERSION"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
helm pull oci://ghcr.io/nvidia/nvsentinel --version "$NVSENTINEL_VERSION" --untar --untardir "$T"
CRDS="$T/nvsentinel/charts/mongodb-store/charts/psmdb-operator/crds"
k apply --server-side --force-conflicts -f "$CRDS" >/dev/null
k wait --for=condition=Established -f "$CRDS" --timeout=120s >/dev/null
helm upgrade --install nvsentinel "$T/nvsentinel" --kube-context "$CTX" \
  --namespace nvsentinel --create-namespace -f "$DIR/values/nvsentinel-values.yaml" --timeout 5m
k -n nvsentinel wait --for=condition=complete job -l app.kubernetes.io/name=create-mongodb-database --timeout=900s || echo "WARN: db setup job not complete yet"
for i in $(seq 1 120); do
  nr=$(k -n nvsentinel get pods --field-selector=status.phase!=Succeeded -o 'jsonpath={range .items[*]}{.metadata.name}{" "}{.status.conditions[?(@.type=="Ready")].status}{"\n"}{end}' | grep -vE ' True$' || true)
  [[ -z "$nr" ]] && { say "all NVSentinel pods Ready"; break; }; sleep 5
done
k -n nvsentinel get pods -o wide
say "done"
