#!/usr/bin/env bash
# Live view of NVSentinel on every GPU node of a kind cluster. Redraws every 2s; Ctrl-C to stop.
# Usage: lab/watch-gpu-cluster.sh [cluster-name] [workload-label]
#   defaults: clusterproof-demo-cluster, app=gpu-sample-workload
set -u
CLUSTER="${1:-clusterproof-demo-cluster}"
WL="${2:-app=gpu-sample-workload}"
CTX="kind-$CLUSTER"
k() { kubectl --context "$CTX" "$@" 2>/dev/null; }
B=$'\033[1m'; R=$'\033[31m'; G=$'\033[32m'; Y=$'\033[33m'; D=$'\033[2m'; N=$'\033[0m'

while true; do
  nodes_json="$(k get nodes -l nvidia.com/gpu.present=true -o json)"
  out="$(
    printf '%sNVSentinel live view%s  %s   cluster %s   (Ctrl-C to stop)\n\n' "$B" "$N" "$(date +%T)" "$CLUSTER"
    printf '%s%-36s %-14s %-5s %-24s %s%s\n' "$B" "GPU NODE" "STATUS" "GPUS" "NVSENTINEL STATE" "FAILING GPU CHECKS" "$N"
    jq -r '.items[] | [.metadata.name,
        (if .spec.unschedulable then "CORDONED" else "schedulable" end),
        (.status.allocatable["nvidia.com/gpu"] // "-"),
        (.metadata.labels["dgxc.nvidia.com/nvsentinel-state"] // "-"),
        ([.status.conditions[] | select((.type|startswith("Gpu")) and .status=="True") | .type] | if length==0 then "none" else join(",") end)] | @tsv' <<<"$nodes_json" |
    while IFS=$'\t' read -r name st gpus state failing; do
      if [[ "$st" == CORDONED ]]; then sc="$R"; else sc="$G"; fi
      if [[ "$failing" == none ]]; then fc="$G"; else fc="$R"; fi
      printf '%-36s %s%-14s%s %-5s %s%-24s%s %s%s%s\n' "$name" "$sc" "$st" "$N" "$gpus" "$Y" "$state" "$N" "$fc" "$failing" "$N"
    done
    msgs="$(jq -r '.items[] | .metadata.name as $n | .status.conditions[] | select((.type|startswith("Gpu")) and .status=="True") | "  \($n|sub(".*-";"")): \(.message[0:110])"' <<<"$nodes_json")"
    [[ -n "$msgs" ]] && printf '\n%sWhy%s\n%s%s%s\n' "$B" "$N" "$R" "$msgs" "$N"
    printf '\n%sWorkload (%s)%s\n' "$B" "$WL" "$N"
    k get pods -A -l "$WL" -o wide --no-headers | awk '{printf "  %-40s %-10s %s\n", $2, $4, $8}'
  )"
  clear
  printf '%s\n' "$out"
  sleep 2
done
