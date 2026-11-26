#!/usr/bin/env bash
# Health check for clusterproof-demo-cluster: GPUs, NVSentinel, Prometheus, Grafana.
# Usage: lab/verify.sh   (exit 0 = all checks pass)
set -uo pipefail
export PATH="/opt/homebrew/bin:$HOME/.orbstack/bin:$PATH"
CTX=kind-clusterproof-demo-cluster
k() { kubectl --context "$CTX" "$@"; }
prom() { k get --raw "/api/v1/namespaces/monitoring/services/monitoring-kube-prometheus-prometheus:9090/proxy/api/v1/query?query=$1" 2>/dev/null | jq -r '.data.result[0].value[1] // 0' 2>/dev/null || echo 0; }

# Prometheus is created by its operator after helm returns, so wait for the server pod itself.
for i in $(seq 1 60); do
  k -n monitoring get pod -l app.kubernetes.io/name=prometheus -o name 2>/dev/null | grep -q . && break; sleep 5
done
k -n monitoring wait --for=condition=Ready pod -l app.kubernetes.io/name=prometheus --timeout=300s >/dev/null 2>&1

# Expected GPUs per Mokka server, by profile: H100 and B200 have 8, GB200 has 4.
expect=0
for p in $(k get nodes -l lab.clusterproof/mock-gpu -o jsonpath='{range .items[*]}{.metadata.labels.lab\.clusterproof/mock-gpu}{"\n"}{end}'); do
  case "$p" in gb200|gb300) expect=$((expect + 4)) ;; *) expect=$((expect + 8)) ;; esac
done
gpus=0
for i in $(seq 1 36); do gpus=$(prom 'count(DCGM_FI_DEV_GPU_TEMP_CELSIUS)'); [[ "$gpus" -ge "$expect" ]] && break; sleep 5; done
alloc=$(k get nodes -o json | jq '[.items[].status.allocatable["nvidia.com/gpu"] // "0" | tonumber] | add')
failing=$(k get nodes -o json | jq '[.items[].status.conditions[] | select((.type|startswith("Gpu")) and .status=="True")] | length')
cordoned=$(k get nodes -o json | jq '[.items[] | select(.spec.unschedulable==true)] | length')
notready=$(k get pods -A --no-headers | grep -vE "Running|Completed" | wc -l | tr -d ' ')
page=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 http://localhost:3001/healthz || true)
grafana=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 http://localhost:3000/api/health || true)

ok=0
line() { if [[ "$3" == pass ]]; then printf '  PASS  %-34s %s\n' "$1" "$2"; else printf '  FAIL  %-34s %s\n' "$1" "$2"; ok=1; fi; }
line "GPUs Kubernetes can schedule" "$alloc of $expect" "$([[ "$alloc" == "$expect" ]] && echo pass)"
line "GPUs reporting metrics" "$gpus of $expect" "$([[ "$gpus" -ge "$expect" ]] && echo pass)"
line "failing NVSentinel GPU checks" "$failing"          "$([[ "$failing" == 0 ]] && echo pass)"
line "cordoned nodes" "$cordoned"                        "$([[ "$cordoned" == 0 ]] && echo pass)"
line "pods not Running/Completed" "$notready"            "$([[ "$notready" == 0 ]] && echo pass)"
line "Grafana http://localhost:3000" "HTTP $grafana"     "$([[ "$grafana" == 200 ]] && echo pass)"
line "Topology page http://localhost:3001" "HTTP $page"  "$([[ "$page" == 200 ]] && echo pass)"
exit $ok
