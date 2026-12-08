#!/usr/bin/env bash
# Instala no Minikube da VM o que o HPA e o VPA precisam. Rodar na VM, uma vez.
#   1. metrics-server (addon do Minikube): fornece CPU e memória dos pods ao HPA e ao `kubectl top`;
#   2. VPA (recommender, updater e admission-controller), na última versão publicada.
# Pode ser executado de novo: o que já existe é reaproveitado.
set -euo pipefail

echo ">>> metrics-server"
minikube addons enable metrics-server
kubectl -n kube-system rollout status deploy/metrics-server --timeout=180s

echo ">>> VPA"
if ! kubectl get crd verticalpodautoscalers.autoscaling.k8s.io >/dev/null 2>&1; then
  # só as tags de versão do VPA (vertical-pod-autoscaler-1.x.y), não as do chart Helm
  TAG=$(git ls-remote --tags --refs https://github.com/kubernetes/autoscaler.git 'vertical-pod-autoscaler-[0-9]*' \
    | sed 's#.*/##' | sort -V | tail -1)
  echo "Versão: $TAG"
  rm -rf ~/autoscaler
  git -c advice.detachedHead=false clone -q --depth 1 --branch "$TAG" https://github.com/kubernetes/autoscaler.git ~/autoscaler
  (cd ~/autoscaler/vertical-pod-autoscaler && ./hack/vpa-up.sh)
fi
for D in vpa-recommender vpa-updater vpa-admission-controller; do
  kubectl -n kube-system rollout status deploy/$D --timeout=180s
done

echo ">>> Conferência (o metrics-server leva ~1 min para ter as primeiras leituras)"
sleep 60
kubectl top pods -n atividade5
kubectl get pods -n kube-system | grep -E 'metrics-server|vpa-'
