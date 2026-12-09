#!/usr/bin/env bash
# Roda um experimento a partir do PC: prepara a app e coleta as métricas na VM (via SSH)
# enquanto o Locust gera a carga daqui. Os resultados ficam em results/<app>/<politica>/.
# uso: run-experiment.sh <cpu-bound|memory-bound|io-bound> <baseline|hpa-a|hpa-b|vpa-a|vpa-b>
set -euo pipefail
APP=$1; POLICY=$2

VM_IP=${VM_IP:-150.165.85.77}
SSH_KEY=${SSH_KEY:-$HOME/.ssh/lsd-poi-3}
SSH=(ssh -p 6700 -i "$SSH_KEY" -o BatchMode=yes -o ServerAliveInterval=30 "ubuntu@$VM_IP")
REMOTE=POI-Atividade-5-K8S/autoscaling
declare -A PORTA=( [cpu-bound]=6701 [memory-bound]=6702 [io-bound]=6703 )

DIR=$(cd "$(dirname "$0")/.." && pwd)
OUT="$DIR/results/$APP/$POLICY"
TMP="/tmp/metrics-$APP-$POLICY.csv"
mkdir -p "$OUT"

echo ">>> $APP | $POLICY | $(date '+%H:%M:%S')"
"${SSH[@]}" "$REMOTE/scripts/vm-prepare.sh $APP $POLICY"

"${SSH[@]}" "nohup $REMOTE/scripts/collect-metrics.sh $APP $TMP >/dev/null 2>&1 & echo \$! > /tmp/collector.pid"
trap '"${SSH[@]}" "kill \$(cat /tmp/collector.pid) 2>/dev/null || true"' EXIT

APP=$APP locust -f "$DIR/load/locustfile.py" --headless --only-summary \
  --host "http://$VM_IP:${PORTA[$APP]}" \
  --csv "$OUT/locust" --csv-full-history --html "$OUT/locust.html" || true

"${SSH[@]}" "kill \$(cat /tmp/collector.pid) 2>/dev/null || true;
  kubectl describe hpa -n atividade5 2>/dev/null; kubectl describe vpa -n atividade5 2>/dev/null" > "$OUT/autoscaler.txt"
"${SSH[@]}" "kubectl get events -n atividade5 --sort-by=.lastTimestamp" > "$OUT/events.txt"
"${SSH[@]}" "cat $TMP" > "$OUT/metrics.csv"
echo ">>> resultados em $OUT"
