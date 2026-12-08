#!/usr/bin/env bash
# Roda os 15 experimentos (3 apps x 5 cenários), cerca de 12 min cada, ~3 h no total. Roda no PC.
# Experimentos que já têm resultado são pulados; para refazer um, apague a pasta dele em results/.
# uso: run-all.sh [app ...]     (sem argumentos, roda as três apps)
set -uo pipefail
DIR=$(cd "$(dirname "$0")" && pwd)
APPS=${*:-cpu-bound memory-bound io-bound}

for APP in $APPS; do
  for POLICY in baseline hpa-a hpa-b vpa-a vpa-b; do
    if [ -s "$DIR/../results/$APP/$POLICY/metrics.csv" ]; then
      echo ">>> $APP | $POLICY já feito, pulando"
      continue
    fi
    "$DIR/run-experiment.sh" "$APP" "$POLICY" || echo "!!! $APP | $POLICY falhou"
  done
done
