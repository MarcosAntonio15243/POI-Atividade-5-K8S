"""Gera a tabela-resumo e os gráficos dos experimentos de HPA e VPA. Roda no PC.

Lê results/<app>/<politica>/locust_stats_history.csv (carga) e metrics.csv (cluster)
e grava em analysis/graficos/:
  - resumo.csv: por app, política e fase, vazão, latência, falhas, réplicas, CPU e memória;
  - <app>_<métrica>.png: barras comparando as políticas em cada fase;
  - <app>_timeline.png: a evolução de cada política ao longo do experimento.

uso: python3 analysis/analyze.py
"""
import os
import re

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(HERE, "..", "results")
OUT = os.path.join(HERE, "graficos")

APPS = ["cpu-bound", "memory-bound", "io-bound"]
POLICIES = ["baseline", "hpa-a", "hpa-b", "vpa-a", "vpa-b"]
# mesmas fases de load/locustfile.py: (nome, início em s, fim em s)
PHASES = [("baixo", 0, 120), ("medio", 120, 300), ("alto", 300, 480), ("recuperacao", 480, 600)]
PHASE_NAMES = [p[0] for p in PHASES]


def phase_of(t):
    for name, start, end in PHASES:
        if start <= t < end:
            return name
    return None


def cpu_millicores(value):
    value = str(value)
    if value.endswith("m"):
        return float(value[:-1])
    try:
        return float(value) * 1000
    except ValueError:
        return float("nan")


def mem_mib(value):
    match = re.fullmatch(r"([\d.]+)(Ki|Mi|Gi|k|M|G)?", str(value))
    if not match:
        return float("nan")
    number, unit = float(match.group(1)), match.group(2) or ""
    factor = {"Ki": 1 / 1024, "Mi": 1, "Gi": 1024, "k": 1000 / 2**20, "M": 1e6 / 2**20,
              "G": 1e9 / 2**20, "": 1 / 2**20}[unit]
    return number * factor


def load_run(app, policy):
    """Devolve (carga, cluster) com a coluna t em segundos desde o início da carga."""
    folder = os.path.join(RESULTS, app, policy)
    history_file = os.path.join(folder, "locust_stats_history.csv")
    metrics_file = os.path.join(folder, "metrics.csv")
    if not (os.path.exists(history_file) and os.path.exists(metrics_file)):
        return None

    load = pd.read_csv(history_file)
    load = load[load["Name"] == "Aggregated"].copy()
    for col in ["Requests/s", "Failures/s", "50%", "95%"]:
        load[col] = pd.to_numeric(load[col], errors="coerce")
    t0 = load["Timestamp"].min()
    load["t"] = load["Timestamp"] - t0
    load["fase"] = load["t"].map(phase_of)

    cluster = pd.read_csv(metrics_file)
    cluster["t"] = cluster["timestamp"] - t0
    cluster["cpu_req_m"] = cluster["cpu_req"].map(cpu_millicores)
    cluster["mem_req_mi"] = cluster["mem_req"].map(mem_mib)
    cluster["fase"] = cluster["t"].map(phase_of)
    return load, cluster


def summarize(runs):
    rows = []
    for (app, policy), (load, cluster) in runs.items():
        for phase in PHASE_NAMES:
            lp = load[load["fase"] == phase]
            cp = cluster[cluster["fase"] == phase]
            if lp.empty:
                continue
            requests = lp["Total Request Count"].max() - lp["Total Request Count"].min()
            failures = lp["Total Failure Count"].max() - lp["Total Failure Count"].min()
            rows.append({
                "app": app, "politica": policy, "fase": phase,
                "vazao_rps": lp["Requests/s"].mean(),
                "latencia_p50_ms": lp["50%"].mean(),
                "latencia_p95_ms": lp["95%"].mean(),
                "falhas_pct": 100 * failures / requests if requests else 0.0,
                "replicas_media": cp["replicas"].mean(),
                "replicas_max": cp["replicas"].max(),
                "cpu_m": cp["cpu_m"].mean(),
                "mem_mi": cp["mem_mi"].mean(),
                "cpu_req_m": cp["cpu_req_m"].mean(),
                "mem_req_mi": cp["mem_req_mi"].mean(),
            })
    return pd.DataFrame(rows)


BAR_METRICS = [
    ("latencia_p95_ms", "Latência p95 (ms)"),
    ("vazao_rps", "Vazão (req/s)"),
    ("falhas_pct", "Falhas (%)"),
    ("replicas_media", "Réplicas (média)"),
    ("cpu_m", "CPU total (millicores)"),
    ("mem_mi", "Memória total (MiB)"),
]


def plot_bars(summary):
    for app, data in summary.groupby("app"):
        for col, label in BAR_METRICS:
            table = data.pivot(index="fase", columns="politica", values=col)
            table = table.reindex(index=[p for p in PHASE_NAMES if p in table.index],
                                  columns=[p for p in POLICIES if p in table.columns])
            ax = table.plot.bar(rot=0, figsize=(9, 4.5))
            ax.set_title(f"{app}: {label} por fase de demanda")
            ax.set_xlabel("Fase de demanda")
            ax.set_ylabel(label)
            ax.grid(axis="y", alpha=0.3)
            plt.tight_layout()
            plt.savefig(os.path.join(OUT, f"{app}_{col}.png"), dpi=130)
            plt.close()


TIMELINE = [
    ("load", "User Count", "Usuários simultâneos"),
    ("load", "Requests/s", "Vazão (req/s)"),
    ("load", "95%", "Latência p95 (ms)"),
    ("cluster", "replicas", "Réplicas"),
    ("cluster", "cpu_m", "CPU total (m)"),
    ("cluster", "mem_mi", "Memória total (MiB)"),
    ("cluster", "cpu_req_m", "Request de CPU por pod (m)"),
]


def plot_timelines(runs):
    for app in APPS:
        app_runs = {p: runs[(app, p)] for p in POLICIES if (app, p) in runs}
        if not app_runs:
            continue
        fig, axes = plt.subplots(len(TIMELINE), 1, figsize=(10, 2.2 * len(TIMELINE)), sharex=True)
        for policy, (load, cluster) in app_runs.items():
            for ax, (source, col, _) in zip(axes, TIMELINE):
                df = load if source == "load" else cluster
                ax.plot(df["t"], df[col], label=policy, linewidth=1.3)
        for ax, (_, _, label) in zip(axes, TIMELINE):
            ax.set_ylabel(label, fontsize=8)
            ax.grid(alpha=0.3)
            for _, start, _ in PHASES[1:]:
                ax.axvline(start, color="gray", linestyle=":", linewidth=0.8)
        axes[0].legend(ncol=len(app_runs), fontsize=8, loc="upper left")
        axes[0].set_title(f"{app}: comportamento ao longo do experimento (baixo | médio | alto | recuperação)")
        axes[-1].set_xlabel("Tempo desde o início da carga (s)")
        plt.tight_layout()
        plt.savefig(os.path.join(OUT, f"{app}_timeline.png"), dpi=130)
        plt.close()


def main():
    os.makedirs(OUT, exist_ok=True)
    runs = {}
    for app in APPS:
        for policy in POLICIES:
            run = load_run(app, policy)
            if run is not None:
                runs[(app, policy)] = run
    if not runs:
        print(f"Nenhum resultado em {RESULTS}")
        return

    summary = summarize(runs)
    summary["fase"] = pd.Categorical(summary["fase"], PHASE_NAMES, ordered=True)
    summary = summary.sort_values(["app", "politica", "fase"])
    summary.round(2).to_csv(os.path.join(OUT, "resumo.csv"), index=False)
    plot_bars(summary)
    plot_timelines(runs)

    pd.set_option("display.width", 200)
    print(summary.round(1).to_string(index=False))
    print(f"\nGráficos e resumo.csv em {OUT}")


if __name__ == "__main__":
    main()
