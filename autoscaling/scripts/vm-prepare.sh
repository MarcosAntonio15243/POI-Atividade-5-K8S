#!/usr/bin/env bash
# Deixa a app no estado da Atividade 5.1 e aplica a política do experimento. Roda na VM.
# uso: vm-prepare.sh <cpu-bound|memory-bound|io-bound> <baseline|hpa-a|hpa-b|vpa-a|vpa-b>
set -euo pipefail
APP=$1; POLICY=$2; NS=atividade5
ROOT=$(cd "$(dirname "$0")/../.." && pwd)

# HPA e VPA nunca ficam ativos juntos: remove qualquer política anterior do namespace
kubectl delete hpa --all -n $NS --ignore-not-found
kubectl delete vpa --all -n $NS --ignore-not-found

# volta réplicas e recursos aos do manifesto e recria os pods
kubectl apply -f "$ROOT/k8s/$APP.yaml"
kubectl rollout restart deploy/$APP -n $NS
kubectl rollout status deploy/$APP -n $NS --timeout=300s

if [ "$POLICY" != baseline ]; then
  kubectl apply -f "$ROOT/autoscaling/${POLICY%-*}/$APP-${POLICY#*-}.yaml"
fi

# tempo para o metrics-server ler os pods novos e o HPA/VPA começar a observar
sleep 60
