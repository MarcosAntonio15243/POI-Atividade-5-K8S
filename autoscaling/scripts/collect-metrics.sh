#!/usr/bin/env bash
# Grava a cada 5 s as réplicas, o uso e os requests de CPU e memória de uma app. Roda na VM.
# uso: collect-metrics.sh <app> <arquivo.csv>    (pare com kill)
APP=$1; OUT=$2; NS=atividade5

echo "timestamp,replicas,ready,cpu_m,mem_mi,cpu_req,mem_req" > "$OUT"
while true; do
  TS=$(date +%s)
  read -r REPLICAS READY < <(kubectl get deploy "$APP" -n $NS \
    -o jsonpath='{.status.replicas} {.status.readyReplicas}{"\n"}')
  # soma de todos os pods da app (millicores e MiB)
  read -r CPU MEM < <(kubectl top pods -n $NS -l app="$APP" --no-headers 2>/dev/null \
    | awk '{gsub("m","",$2); gsub("Mi","",$3); c+=$2; m+=$3} END {print c+0, m+0}')
  # requests do primeiro pod: mostra quando o VPA troca os valores
  REQ=$(kubectl get pods -n $NS -l app="$APP" \
    -o jsonpath='{.items[0].spec.containers[0].resources.requests.cpu},{.items[0].spec.containers[0].resources.requests.memory}')
  echo "$TS,${REPLICAS:-0},${READY:-0},$CPU,$MEM,$REQ" >> "$OUT"
  sleep 5
done
