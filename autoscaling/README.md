# Atividade 5.2: provisionamento automático com HPA e VPA

Esta parte continua a Atividade 5.1. As três aplicações já rodam no Minikube da VM `vm-k8s-grupo-16`, no namespace `atividade5`:

| App | Deployment / Service | NodePort | Acesso externo | Rota usada na carga |
|---|---|---|---|---|
| CPU-bound | `cpu-bound` | 30001 | `150.165.85.77:6701` | `/matriz?tamanho=200` |
| Memory-bound | `memory-bound` | 30002 | `150.165.85.77:6702` | `/memory?size_mb=64&passes=3` |
| IO-bound | `io-bound` | 30003 | `150.165.85.77:6703` | `/io/simple` |

O código das apps e os manifestos de `k8s/` não mudam. Tudo desta atividade fica nesta pasta:

```
autoscaling/
  install/install.sh          instala metrics-server e VPA (na VM)
  hpa/<app>-{a,b}.yaml        duas políticas de HPA por app
  vpa/<app>-{a,b}.yaml        duas políticas de VPA por app
  load/locustfile.py          carga em fases (no PC)
  scripts/vm-prepare.sh       reseta a app e aplica a política (na VM)
  scripts/collect-metrics.sh  coleta réplicas, CPU, memória e requests a cada 5 s (na VM)
  scripts/run-experiment.sh   um experimento completo (no PC, comanda a VM por SSH)
  scripts/run-all.sh          os 15 experimentos (no PC)
  analysis/analyze.py         tabela-resumo e gráficos (no PC)
  results/                    dados brutos de cada experimento
```

## 1. Instalação dos serviços

O HPA precisa do **metrics-server**, que expõe o uso de CPU e memória dos pods pela Metrics API. O Minikube o traz como addon, mas ele estava desativado.

O **VPA** não faz parte do Kubernetes. Ele é instalado a partir do repositório `kubernetes/autoscaler`, na última versão publicada, e é composto por três peças:

- **recommender:** observa o consumo e calcula os requests ideais;
- **updater:** despeja os pods cujos requests estão fora da recomendação;
- **admission-controller:** grava os novos valores nos pods recriados.

Na VM:

```bash
cd ~/POI-Atividade-5-K8S
./autoscaling/install/install.sh
```

Conferência: `kubectl top pods -n atividade5` deve mostrar o consumo dos pods, e `kubectl get pods -n kube-system` deve listar `metrics-server`, `vpa-recommender`, `vpa-updater` e `vpa-admission-controller`.

## 2. Políticas de provisionamento

**HPA (horizontal).** Muda o número de réplicas.

| | HPA-A (agressiva) | HPA-B (conservadora) |
|---|---|---|
| Métrica | CPU a 50% do request | CPU a 80% do request **ou** memória média por pod acima de 200Mi (cpu-bound e io-bound) ou 400Mi (memory-bound) |
| Réplicas | 1 a 8 | 1 a 4 |
| Subida | sem espera, até dobrar a cada 15 s | após 60 s estável, 1 pod por minuto |
| Descida | após 60 s estável, rápida | após 300 s estável, 1 pod por minuto |

A memória da HPA-B usa valor absoluto (`AverageValue`) porque, em repouso, o memory-bound (2 workers) já ocupa cerca de 167Mi, 65% do request de 256Mi. Cada requisição dele aloca 64MB, então uma meta de 80% seria ultrapassada com uma ou duas requisições simultâneas, e o HPA escalaria praticamente com qualquer carga. Com valor absoluto, o limite representa quanta memória a carga acrescentou. Em repouso, o cpu-bound usa cerca de 33Mi e o io-bound cerca de 40Mi.

**VPA (vertical).** Muda os requests e limits dos pods, recriando-os (`updateMode: Recreate`).

| | VPA-A (ampla) | VPA-B (restrita) |
|---|---|---|
| Recursos ajustados | requests e limits (mantém a proporção do manifesto) | só requests (`RequestsOnly`) |
| Faixa de CPU | 50m a 2 | 100m a 500m |
| Faixa de memória | 128Mi a 1Gi | 128Mi a 512Mi |

As duas usam `minReplicas: 1`, porque o updater do VPA, por padrão, só despeja pods de Deployments com 2 réplicas ou mais. **HPA e VPA nunca ficam ativos ao mesmo tempo:** os dois reagiriam à mesma métrica de CPU, e o `vm-prepare.sh` remove qualquer política antes de aplicar a próxima.

## 3. Metodologia dos testes de carga

- **Cenários:** para cada app, 5 configurações: `baseline` (sem autoscaler, como na 5.1), `hpa-a`, `hpa-b`, `vpa-a` e `vpa-b`. São 15 experimentos.
- **Gerador de carga:** Locust rodando no PC, fora da VM, para não disputar as 4 vCPUs com as apps. As requisições passam pelo balanceador do LSD e chegam ao NodePort, que distribui entre as réplicas.
- **Níveis de demanda:** cada experimento passa pelas mesmas 4 fases, totalizando 10 minutos. Cada usuário faz uma requisição e espera de 0,5 a 1,5 s.

| Fase | Duração | cpu-bound | memory-bound | io-bound |
|---|---|---|---|---|
| baixa | 2 min | 2 usuários | 1 | 5 |
| média | 3 min | 6 | 4 | 20 |
| alta | 3 min | 15 | 8 | 50 |
| recuperação (baixa) | 2 min | 2 | 1 | 5 |

- **Preparação:** antes de cada experimento, a app volta ao manifesto da 5.1, os pods são recriados, a política é aplicada e o script espera 60 s.
- **Métricas coletadas:**
  - pelo Locust, a cada segundo: vazão (req/s), latência p50 e p95 e falhas;
  - na VM, a cada 5 s: réplicas, CPU e memória somadas dos pods (`kubectl top`) e requests do pod, que mostram as mudanças do VPA;
  - ao final: `kubectl describe` do HPA/VPA (eventos e recomendações) e os eventos do namespace.

## 4. Como executar

No PC, uma vez:

```bash
python3 -m venv ~/.venvs/poi && ~/.venvs/poi/bin/pip install locust pandas matplotlib
```

Copiar esta pasta para a VM (ou `git pull` lá depois do push):

```bash
rsync -av -e "ssh -p 6700 -i ~/.ssh/lsd-poi-3" autoscaling/ ubuntu@150.165.85.77:POI-Atividade-5-K8S/autoscaling/ --exclude results
```

Um experimento isolado, ou todos (cerca de 3 h; experimentos já feitos são pulados):

```bash
source ~/.venvs/poi/bin/activate
./autoscaling/scripts/run-experiment.sh cpu-bound hpa-a
./autoscaling/scripts/run-all.sh
```

Gráficos e tabela-resumo, gravados em `analysis/graficos/`:

```bash
python3 autoscaling/analysis/analyze.py
```

## 5. Resultados

Preencher a partir de `analysis/graficos/resumo.csv` e dos gráficos `<app>_timeline.png` e `<app>_<métrica>.png`.

### cpu-bound
### memory-bound
### io-bound

## 6. Conclusões

Comparar, para cada app:

- **Latência e vazão na fase alta:** qual política segurou melhor o p95 e a vazão em relação ao baseline?
- **Custo:** quantas réplicas, ou quanto request, cada política usou?
- **Tempo de reação:** quanto o HPA levou para escalar e o quanto o scale-down demorou na fase de recuperação?
- **Efeito das recriações do VPA:** houve falhas ou picos de latência quando os pods foram recriados? As recomendações fizeram sentido para cada tipo de app?
