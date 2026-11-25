"""Trazas: forma del árbol (con un callback propio, sin red) y activación de Langfuse."""

from __future__ import annotations

from langchain_core.callbacks import BaseCallbackHandler

import analista.tracing as T
from analista.agents.pipeline import run_pipeline
from fakes import ScriptedLLM, as_json, cifra, extraction, final, sql


class Recorder(BaseCallbackHandler):
    """Registra cada paso (Runnable) con su padre: la misma información que recibe Langfuse."""

    def __init__(self):
        self.runs: dict = {}  # run_id -> (nombre, parent_run_id, entrada)

    def on_chain_start(self, serialized, inputs, *, run_id, parent_run_id=None, name=None, **kw):
        label = name or (serialized or {}).get("name")
        self.runs[run_id] = (label, parent_run_id, inputs)

    def children(self, name: str) -> list[str]:
        ids = [rid for rid, (n, _, _) in self.runs.items() if n == name]
        return [n for rid in ids for (n, parent, _) in self.runs.values() if parent == rid]

    def parent_of(self, name: str) -> list[str]:
        return [self.runs[p][0] for (n, p, _) in self.runs.values() if n == name and p in self.runs]

    def inputs_of(self, name: str) -> list:
        return [i for (n, _, i) in self.runs.values() if n == name]


def run_traced(write_csv, load, big, small, config):
    ingest, runner = load(write_csv("producto;ventas\nA;10\nB;20\nC;30\n", name="ventas.csv"))
    return run_pipeline("¿Cuánto se vendió?", ingest, runner, ScriptedLLM(big), ScriptedLLM(small), config=config)


APROBADO = {"aprobado": True, "problemas": [], "instrucciones": ""}


def test_arbol_de_la_traza(write_csv, load):
    rec = Recorder()
    big = [sql("SELECT sum(venta) FROM ventas"),        # error de SQL: también se traza
           sql("SELECT sum(ventas) FROM ventas"), final("Se vendieron 60 [q2]."), as_json(APROBADO)]
    small = [as_json({"subpreguntas": ["¿Cuánto se vendió?"]}), extraction([cifra(60, "q2")])]
    run_traced(write_csv, load, big, small, {"callbacks": [rec], "run_name": "analista"})

    # Raíz: el flujo completo con sus nodos, en orden.
    roots = [n for (n, parent, _) in rec.runs.values() if parent is None]
    assert roots == ["analista"]
    top = [c for c in rec.children("analista") if c in
           {"planificar", "analizar", "verificar", "visualizar", "reportar"}]
    assert top == ["planificar", "analizar", "verificar", "visualizar", "reportar"]

    # El Analyst es un subgrafo dentro del nodo `analizar` (el callback se hereda solo).
    assert rec.parent_of("analyst") == ["analizar"]
    assert {"decidir", "actuar", "estructurar"} <= set(rec.children("analyst"))

    # Cada SQL es un paso propio dentro de `actuar`, con la consulta como entrada.
    assert rec.parent_of("ejecutar_sql") == ["actuar", "actuar"]
    assert [i["sql"] for i in rec.inputs_of("ejecutar_sql")] == [
        "SELECT sum(venta) FROM ventas", "SELECT sum(ventas) FROM ventas"]

    # La verificación determinista del Critic también aparece.
    assert rec.parent_of("verificacion_determinista") == ["verificar"]


def test_sin_keys_no_se_traza(monkeypatch):
    monkeypatch.setattr(T, "load_dotenv", lambda: None)  # que no lea el .env real
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    tr = T.start_tracing(session_id="s1")
    assert not tr.enabled and "callbacks" not in tr.config
    assert tr.trace_url() is None
    tr.flush()  # no hace nada ni falla


def test_con_keys_arma_callback_y_metadata(monkeypatch):
    monkeypatch.setattr(T, "load_dotenv", lambda: None)
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")
    monkeypatch.setenv("LANGFUSE_BASE_URL", "http://localhost:1")  # nunca se contacta en el test
    tr = T.start_tracing(session_id="archivo-1", user_id="u1", tags=["demo"])
    assert tr.enabled and len(tr.config["callbacks"]) == 1
    assert tr.config["metadata"] == {
        "langfuse_session_id": "archivo-1", "langfuse_user_id": "u1", "langfuse_tags": ["demo"]}
    assert tr.config["run_name"] == "analista"
