"""Recuperación ante fallas: modelos de respaldo, checkpointer y aprobación del plan."""

from __future__ import annotations

import httpx
import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from analista import llm as L
from analista.agents.pipeline import PipelineNotFound, PlanApproval, resume_pipeline, run_pipeline
from analista.checkpoints import open_checkpointer
from analista.sql_tool import SQLRunner
from fakes import ScriptedLLM, as_json, chat_model, cifra, extraction, final, sql

APROBADO = as_json({"aprobado": True, "problemas": [], "instrucciones": ""})


def plan(*subqs):
    return as_json({"subpreguntas": list(subqs)})


# ---------------------------------------------------------------------------
# Modelos de respaldo (llm.py), con los errores de Groq simulados y sin red
# ---------------------------------------------------------------------------

def groq_error(cls_name: str, status: int, message: str, retry_after: str | None = None):
    import groq

    headers = {"retry-after": retry_after} if retry_after else {}
    response = httpx.Response(status, headers=headers, request=httpx.Request("POST", "https://api.groq.com"))
    return getattr(groq, cls_name)(message, response=response, body=None)


PER_DAY = ("RateLimitError", 429, "Rate limit reached for model on tokens per day (TPD): Limit 200000, "
           "Used 199219, Requested 3962. Please try again in 22m54.192s.", "1374")
PER_MINUTE = ("RateLimitError", 429, "Rate limit reached on tokens per minute (TPM): Limit 8000. "
              "Please try again in 0.01s.", "0.01")


@pytest.fixture
def groq(monkeypatch):
    """Reemplaza la llamada a Groq: `responses[modelo]` es una lista de errores o textos."""
    from langchain_groq import ChatGroq

    responses: dict[str, list] = {}
    calls: list[str] = []
    sleeps: list[float] = []

    def fake_generate(self, messages, stop=None, run_manager=None, **kwargs):
        calls.append(self.model_name)
        item = responses[self.model_name].pop(0)
        if isinstance(item, Exception):
            raise item
        msg = AIMessage(item, response_metadata={"model_name": self.model_name})
        return ChatResult(generations=[ChatGeneration(message=msg)])

    monkeypatch.setattr(ChatGroq, "_generate", fake_generate)
    monkeypatch.setattr(L.time, "sleep", sleeps.append)
    return responses, calls, sleeps


def test_limite_por_dia_pasa_al_respaldo_sin_esperar(groq):
    responses, calls, sleeps = groq
    responses |= {"principal": [groq_error(*PER_DAY)], "respaldo": ["hola"]}
    model = L.make_llm("principal", api_key="x", fallbacks=["respaldo"])
    assert model.invoke("¿?").content == "hola"
    assert calls == ["principal", "respaldo"] and sleeps == []


def test_respaldo_tambien_con_herramientas(groq):
    responses, calls, _ = groq
    responses |= {"principal": [groq_error("InternalServerError", 503, "over capacity")], "respaldo": ["ok"]}
    model = L.make_llm("principal", api_key="x", fallbacks=["respaldo"])
    tool = {"type": "function", "function": {"name": "f", "description": "d", "parameters": {"type": "object"}}}
    assert model.bind_tools([tool]).invoke("¿?").content == "ok"
    assert calls == ["principal", "respaldo"]


def test_limite_por_minuto_espera_lo_que_pide_groq(groq):
    responses, calls, sleeps = groq
    responses |= {"principal": [groq_error(*PER_MINUTE), "ya está"], "respaldo": []}
    model = L.make_llm("principal", api_key="x", fallbacks=["respaldo"])
    assert model.invoke("¿?").content == "ya está"
    assert calls == ["principal", "principal"] and sleeps == [pytest.approx(0.51)]


def test_generacion_invalida_no_pasa_al_respaldo(groq):
    # Un 400 (tool_use_failed) lo corrige el Analyst pidiéndole al mismo modelo que reintente.
    import groq as groq_sdk

    responses, calls, _ = groq
    responses |= {"principal": [groq_error("BadRequestError", 400, "tool_use_failed")], "respaldo": ["no"]}
    with pytest.raises(groq_sdk.BadRequestError):
        L.make_llm("principal", api_key="x", fallbacks=["respaldo"]).invoke("¿?")
    assert calls == ["principal"]


def test_sin_respaldo_y_deteccion_del_limite_diario():
    model = L.make_llm("principal", api_key="x", fallbacks=False)
    assert L.model_name(model) == "principal" and not hasattr(model, "fallbacks")
    assert L.is_per_day_limit(groq_error(*PER_DAY)) and not L.is_per_day_limit(groq_error(*PER_MINUTE))
    assert L._retry_after(groq_error("RateLimitError", 429, "Please try again in 1m30.5s.")) == 90.5


# ---------------------------------------------------------------------------
# Flujo completo: respaldo en el informe, reanudación y aprobación del plan
# ---------------------------------------------------------------------------

@pytest.fixture
def data(write_csv, load):
    csv = write_csv("Producto;Ventas\nA;10\nB;20\nC;30\n", name="ventas.csv")
    return load(csv)


@pytest.fixture
def saver(tmp_path):
    cp = open_checkpointer(tmp_path / "checkpoints.sqlite")
    yield cp
    cp.conn.close()


def test_el_informe_avisa_que_respondio_el_respaldo(data):
    ingest, runner = data
    big = chat_model([sql("SELECT sum(ventas) FROM ventas"), final("Total 60 [q1]."), APROBADO],
                     model_name="principal", answered_by="respaldo-70b")
    small = chat_model([plan("¿Total?"), extraction([cifra(60, "q1")])], model_name="chico")
    res = run_pipeline("¿Total?", ingest, runner, big, small)
    assert res.fallback_models == ["respaldo-70b"]
    assert "modelo de respaldo respaldo-70b" in res.report_markdown


def test_reanuda_desde_el_ultimo_nodo_sin_repetir_lo_hecho(data, saver):
    ingest, runner = data
    corte = RuntimeError("se cortó la red")
    big = ScriptedLLM([sql("SELECT sum(ventas) FROM ventas"), final("Total 60 [q1]."), APROBADO, corte], "grande")
    small = ScriptedLLM([plan("¿Total?", "¿Máximo?"), extraction([cifra(60, "q1")])], "chico")
    with pytest.raises(RuntimeError, match="se cortó"):
        run_pipeline("Resumen", ingest, runner, big, small, checkpointer=saver, thread_id="t1")

    # Otro proceso: runner y modelos nuevos. La primera subpregunta no se vuelve a pagar.
    runner2 = SQLRunner(ingest.db_path)
    big2 = ScriptedLLM([sql("SELECT max(ventas) FROM ventas"), final("Máximo 30 [q2]."), APROBADO,
                        final("Total 60 [q1], máximo 30 [q2].")], "grande")
    small2 = ScriptedLLM([extraction([cifra(30, "q2")]), extraction([cifra(60, "q1"), cifra(30, "q2")])], "chico")
    try:
        res = resume_pipeline("t1", ingest, runner2, big2, small2, saver)
    finally:
        runner2.close()
    assert big2.script == [] and small2.script == []
    assert "¿Máximo?" in big2.calls[0]["messages"][1].content  # arrancó en la segunda subpregunta
    assert res.query("q2")["sql"] == "SELECT max(ventas) FROM ventas"  # no repitió q1
    assert "Total 60." in res.report_markdown and "Máximo 30." in res.report_markdown
    # Las respuestas guardadas en el checkpoint se leyeron como objetos, no como dicts.
    assert res.results[0]["answer"].cifras[0].valor == 60 and res.results[0]["critic"].approved


def test_aprobar_el_plan_antes_de_gastar_tokens(data, saver):
    ingest, runner = data
    big, small = ScriptedLLM([], "grande"), ScriptedLLM([plan("¿Total?", "¿Máximo?")], "chico")
    pending = run_pipeline("Resumen", ingest, runner, big, small, checkpointer=saver, approve_plan=True)
    assert isinstance(pending, PlanApproval) and pending.plan == ["¿Total?", "¿Máximo?"]
    assert big.calls == []  # el análisis no empezó

    # La persona deja una sola subpregunta.
    big2 = ScriptedLLM([sql("SELECT sum(ventas) FROM ventas"), final("Total 60 [q1]."), APROBADO], "grande")
    small2 = ScriptedLLM([extraction([cifra(60, "q1")])], "chico")
    res = resume_pipeline(pending.thread_id, ingest, runner, big2, small2, saver, plan=["¿Total vendido?"])
    assert res.plan == ["¿Total vendido?"] and "Total 60." in res.report_markdown

    # Reanudar un flujo terminado devuelve lo guardado sin llamar a ningún modelo.
    again = resume_pipeline(pending.thread_id, ingest, runner, ScriptedLLM([]), ScriptedLLM([]), saver)
    assert again.report_markdown == res.report_markdown


def test_plan_aprobado_tal_cual_y_validaciones(data, saver):
    ingest, runner = data
    with pytest.raises(ValueError, match="checkpointer"):
        run_pipeline("¿Total?", ingest, runner, ScriptedLLM([]), ScriptedLLM([]), approve_plan=True)
    pending = run_pipeline("¿Total?", ingest, runner, ScriptedLLM([]), ScriptedLLM([plan("¿Total?")]),
                           checkpointer=saver, approve_plan=True)
    with pytest.raises(ValueError, match="entre 1 y 4"):
        resume_pipeline(pending.thread_id, ingest, runner, ScriptedLLM([]), ScriptedLLM([]), saver, plan=[" "])
    big = ScriptedLLM([sql("SELECT sum(ventas) FROM ventas"), final("Total 60 [q1]."), APROBADO], "grande")
    res = resume_pipeline(pending.thread_id, ingest, runner, big, ScriptedLLM([extraction([cifra(60, "q1")])]),
                          saver, plan=True)
    assert res.plan == ["¿Total?"]
    with pytest.raises(PipelineNotFound):
        resume_pipeline("no-existe", ingest, runner, ScriptedLLM([]), ScriptedLLM([]), saver)
