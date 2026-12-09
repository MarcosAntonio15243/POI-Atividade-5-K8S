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

Os 15 experimentos rodaram em 08/12/2026. Os dados brutos estão em `results/<app>/<política>/`, a tabela por fase em `analysis/graficos/resumo.csv` e os gráficos em `analysis/graficos/`:

- `<app>_timeline.png`: usuários, vazão, latência p95, réplicas, CPU, memória e request de CPU ao longo dos 10 minutos;
- `<app>_<métrica>.png`: barras por fase de demanda (latência p95, vazão, falhas, réplicas, CPU e memória).

Nas tabelas, "total" é o experimento inteiro (`locust_stats.csv`) e "fase alta" é a média da fase de 3 minutos com mais usuários. Uma requisição conta como falha quando volta 502, a conexão cai ou passa de 30 s sem resposta. Por isso o p95 de 30000 ms significa que pelo menos 5% das requisições estouraram o tempo limite.

### cpu-bound (`/matriz?tamanho=200`, manifesto: 2 réplicas, 250m/1 CPU)

| Política | Requisições | Falhas | p50 total | p95 total | Vazão na fase alta | p95 na fase alta | Réplicas na fase alta | Request de CPU |
|---|---|---|---|---|---|---|---|---|
| baseline | 965 | 9,0% | 2400 ms | 8700 ms | 1,9 req/s | 9429 ms | 2 | 250m |
| hpa-a | **1897** | **2,5%** | **1000 ms** | **2800 ms** | **5,6 req/s** | **2950 ms** | 8 | 250m |
| hpa-b | 1310 | 8,6% | 1300 ms | 6700 ms | 3,3 req/s | 8466 ms | 3 | 250m |
| vpa-a | 286 | 51,4% | 8900 ms | 30000 ms | 0,6 req/s | 28386 ms | 2 | 250m → 50m |
| vpa-b | 938 | 15,6% | 2500 ms | 8500 ms | 2,0 req/s | 10254 ms | 2 | 250m → 100m |

- **HPA-A** foi a melhor política em tudo: começou a escalar ainda na fase baixa, quando 2 usuários já passavam de 50% de CPU, e chegou a 8 réplicas no meio da fase média (1 → 2 → 4 → 6 → 8). Na fase alta, a vazão foi 3 vezes a do baseline e o p95, 3 vezes menor. O custo foi alto: 8 réplicas e cerca de 1,9 CPU em uso, contra 0,36 do baseline. Na recuperação, continuou com 8 réplicas: a janela de 60 s ainda não tinha passado quando o teste acabou.
- **HPA-B** subiu só para 3 réplicas na fase média e chegou a 4 apenas na recuperação, quando a carga já tinha caído. A espera de 60 s e o passo de 1 pod por minuto fazem a política chegar atrasada a um pico que dura 3 minutos. Ainda assim, processou 36% mais requisições que o baseline.
- **VPA-A** foi a pior política. Logo no primeiro minuto, com a app quase ociosa, o recommender sugeriu 50m de CPU (o mínimo permitido) e o updater recriou os pods. Como a VPA-A mantém a proporção do manifesto, o limit caiu de 1 CPU para 200m. A partir daí cada pod rodava a 1/5 da capacidade, a latência ficou acima de 20 s e mais da metade das requisições falhou. O VPA não corrigiu durante a carga porque o request de 50m continuou dentro da faixa entre `Lower Bound` e `Upper Bound` (626m).
- **VPA-B** também reduziu o request (para 100m, o mínimo dela), mas só o request: o limit continuou em 1 CPU. O desempenho ficou parecido com o baseline, com mais falhas na recuperação por causa das recriações.

### memory-bound (`/memory?size_mb=64&passes=3`, manifesto: 1 réplica, 100m/1 CPU, 256Mi/768Mi)

| Política | Requisições | Falhas | p50 total | p95 total | Vazão na fase alta | p95 na fase alta | Falhas na fase alta | Réplicas na fase alta | Request de memória |
|---|---|---|---|---|---|---|---|---|---|
| baseline | 829 | 26,5% | 640 ms | 7300 ms | 1,5 req/s | 14727 ms | 85,5% | 1 | 256Mi |
| hpa-a | **1489** | **0%** | **560 ms** | **1100 ms** | **4,8 req/s** | **1058 ms** | **0%** | 8 | 256Mi |
| hpa-b | 1255 | **0%** | 770 ms | 1900 ms | 3,8 req/s | 1905 ms | **0%** | 4 | 256Mi |
| vpa-a | 813 | 14,8% | 760 ms | 9200 ms | 1,5 req/s | 11276 ms | 46,9% | 1 | 256Mi → ~640Mi |
| vpa-b | 779 | 33,5% | 910 ms | 7900 ms | 1,6 req/s | 15237 ms | 81,4% | 1 | 256Mi → 512Mi |

- Com uma réplica só, o baseline aguenta a fase média, mas na fase alta (8 usuários, cada requisição alocando 64 MB e calculando sobre eles) o pod satura, os probes falham e o Kubernetes reinicia o container: 85% de falhas.
- **As duas políticas de HPA zeraram as falhas.** Quem disparou a escala foi a CPU, não a memória: cada requisição também gasta CPU percorrendo os 64 MB, e o request de CPU é pequeno (100m). A HPA-A foi a 8 réplicas e manteve o p95 perto de 1 s. A HPA-B foi a 4 réplicas e teve p95 de 1,9 s, com metade do custo.
- **O VPA acertou a memória, mas não resolveu o problema.** As recomendações foram coerentes com o tipo da app: a VPA-A subiu o request de memória para cerca de 640Mi e a VPA-B para 512Mi (o teto dela). Porém um pod com mais memória continua sendo um único processo disputando CPU. Na fase alta, a VPA-B teve tantas falhas quanto o baseline. A VPA-A teve menos falhas (47%) porque, ao subir a memória, subiu também o limit de memória. Mas, como ela também baixou o request de CPU para 50m e o limit de CPU para 500m, o p95 continuou alto.

### io-bound (`/io/simple`, manifesto: 1 réplica, 100m/500m CPU)

| Política | Requisições | Falhas | p50 total | Vazão na fase alta | p95 na fase alta | Falhas na fase alta | Réplicas na fase alta | CPU total na fase alta |
|---|---|---|---|---|---|---|---|---|
| baseline | 1132 | 68,8% | 4000 ms | 3,1 req/s | 25089 ms | 92,1% | 1 | ~0 (pod reiniciando) |
| hpa-a | 1176 | **51,1%** | 4300 ms | 2,9 req/s | 20358 ms | **63,6%** | 2 | 86m |
| hpa-b | 1218 | 52,3% | 4800 ms | 2,9 req/s | 19965 ms | **62,5%** | 2 | 146m |
| vpa-a | 1311 | 65,7% | 3200 ms | 2,6 req/s | 26042 ms | 73,3% | 1 | 54m |
| vpa-b | 1111 | 62,0% | 4400 ms | 2,4 req/s | 26796 ms | 81,7% | 1 | ~0 (pod reiniciando) |

- O io-bound foi a app que pior aguentou a carga: falhou já na fase baixa (5 usuários) em todas as políticas. O pod gasta pouca CPU, cerca de 50 a 150m, mas fica bloqueado esperando o disco. Com isso, o liveness probe (tempo limite de 1 s) não recebe resposta, o container é reiniciado e as requisições em andamento falham (502 e conexões fechadas). Durante os reinícios o `kubectl top` não mostra o pod, por isso a CPU aparece como zero em algumas fases.
- **O HPA ajudou pouco, porque a métrica não representa o gargalo.** A CPU passou dos 50% (ou 80%) de um request de 100m só de vez em quando, e as duas políticas chegaram a apenas 2 réplicas, no meio da fase média. A segunda réplica reduziu as falhas da fase alta de 92% para cerca de 63%, mas não bastou.
- **O VPA não tinha o que corrigir.** O recommender sugeriu 25m de CPU (limitado pelo mínimo de cada política: 50m ou 100m) e 250Mi de memória. Ou seja, mandou diminuir a CPU de uma app cujo problema não é CPU. A VPA-A, que também cortou o limit para 250m, teve resultados piores que o baseline na fase alta.

## 6. Conclusões

**1. O HPA foi a escolha certa para picos de demanda, e a política agressiva foi a melhor.** Nas três apps, a HPA-A teve o menor número de falhas, e no cpu-bound e no memory-bound também a maior vazão. Nessas duas, a diferença foi grande (2,5% e 0% de falhas, contra 9% e 26,5% do baseline). O HPA reage em segundos, e cada réplica nova acrescenta capacidade real porque o Service distribui as requisições.

**2. A política conservadora economiza, mas chega atrasada.** A HPA-B usou metade das réplicas da HPA-A. No memory-bound isso bastou (0% de falhas com 4 réplicas). No cpu-bound, porém, a 4ª réplica só chegou na recuperação, depois que o pico já tinha passado. A janela de estabilização e o passo de subida precisam ser menores que a duração esperada dos picos.

**3. O custo da HPA-A aparece na descida.** Com estabilização de 60 s e réplicas máximas, ela terminou todos os experimentos com 8 réplicas, mesmo na fase de 2 usuários. É uma troca explícita: mais recursos ociosos por alguns minutos, em troca de não perder requisições se a carga voltar.

**4. O VPA não serve para picos de curta duração.** Ele decide com base no histórico, e o histórico no início de cada teste era de uma app ociosa. Por isso ele reduziu a CPU de todas as apps logo no primeiro minuto, justamente antes da carga subir. Além disso, cada mudança exige recriar o pod (`Recreate`), o que gera falhas por si só. O VPA é útil para ajustar os requests ao consumo real ao longo de horas ou dias, não para responder a um aumento de carga em minutos.

**5. Ajustar só os requests é mais seguro que ajustar requests e limits.** A VPA-A, que mantém a proporção do manifesto, derrubou os limits junto com os requests e foi a pior política em duas das três apps (cpu-bound: 51% de falhas). A VPA-B (`RequestsOnly`) e os limites mínimos maiores protegeram o desempenho. Quando o VPA mexe nos limits, o `minAllowed` precisa ser escolhido pelo pico de uso, não pelo uso em repouso.

**6. A métrica de escala precisa representar o gargalo.** No memory-bound, a CPU funcionou como métrica porque cada requisição também gasta CPU. No io-bound, nem CPU nem memória refletem a espera por disco: o HPA escalou pouco e o VPA mandou reduzir recursos. Para esse tipo de app seria preciso escalar por uma métrica da própria aplicação (requisições por segundo ou requisições em andamento, via Prometheus e custom metrics) ou começar com mais réplicas.

**7. Os probes da 5.1 amplificaram as falhas.** Os probes usam o tempo limite padrão de 1 s. Quando um pod satura (CPU no cpu-bound e memory-bound, disco no io-bound), o liveness probe não responde a tempo e o Kubernetes reinicia um container que estava apenas ocupado. Os eventos `Unhealthy` e `Killing` em `results/*/*/events.txt` mostram isso, e a maior parte dos 502 e `RemoteDisconnected` vem desses reinícios. Mantivemos os probes como estavam para comparar com a 5.1, mas um `timeoutSeconds` maior no liveness reduziria as falhas em todos os cenários, sobretudo nos que têm poucas réplicas.

**Resumo por app:**

| App | Melhor política | Por quê |
|---|---|---|
| cpu-bound | HPA-A | Escala rápido; a carga é de CPU, exatamente a métrica usada |
| memory-bound | HPA-B (ou HPA-A) | Zera as falhas; a HPA-B faz isso com metade das réplicas |
| io-bound | HPA-A ou HPA-B | As únicas que melhoraram algo, mas nenhuma resolve: falta uma métrica de I/O ou de requisições |

O VPA não foi a melhor política para nenhuma das apps neste cenário de picos. Seu uso adequado seria em modo `Off` ou `Initial`, gerando recomendações de request a partir de dias de uso real, combinado com o HPA.
