"""Carga das três apps nos experimentos de HPA e VPA (Atividade 5.2). Roda no PC, fora da VM.

A app é escolhida pela variável APP (cpu-bound, memory-bound ou io-bound). Todo experimento
passa pelas mesmas fases de demanda, para que as políticas sejam comparadas no mesmo cenário:

    baixa (2 min) -> média (3 min) -> alta (3 min) -> baixa de novo (2 min, mostra o scale-down)

O teste termina sozinho no fim das fases. Exemplo:
    APP=cpu-bound locust -f locustfile.py --headless --host http://150.165.85.77:6701
"""
import os

from locust import HttpUser, LoadTestShape, between, task

APP = os.getenv("APP", "cpu-bound")

# usuários simultâneos nos níveis baixo, médio e alto de cada app
USUARIOS = {
    "cpu-bound": (2, 6, 15),
    "memory-bound": (1, 4, 8),
    "io-bound": (5, 20, 50),
}
ROTAS = {
    "cpu-bound": "/matriz?tamanho=200",
    "memory-bound": "/memory?size_mb=64&passes=3",
    "io-bound": "/io/simple",
}

BAIXO, MEDIO, ALTO = USUARIOS[APP]
# (fase, duração em s, usuários); analysis/analyze.py usa as mesmas durações
FASES = [
    ("baixo", 120, BAIXO),
    ("medio", 180, MEDIO),
    ("alto", 180, ALTO),
    ("recuperacao", 120, BAIXO),
]


class Usuario(HttpUser):
    wait_time = between(0.5, 1.5)

    @task
    def requisicao(self):
        self.client.get(ROTAS[APP], name=ROTAS[APP], timeout=30)


class Fases(LoadTestShape):
    def tick(self):
        tempo = self.get_run_time()
        fim = 0
        for _, duracao, usuarios in FASES:
            fim += duracao
            if tempo < fim:
                return usuarios, usuarios
        return None
