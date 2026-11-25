"""Tests del Analyst con LLMs simulados: se prueba el control del grafo (reintentos, límites,
validaciones), que es lo que no depende de la calidad del modelo."""

from __future__ import annotations

import itertools
import json

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from analista.agents import analyst as A
from analista.agents.analyst import run_analyst
from analista.profile import profile_tables, render_profiles

_ids = itertools.count()


def sql(query: str) -> AIMessage:
    return AIMessage("", tool_calls=[{"name": "ejecutar_sql", "args": {"proposito": "p", "sql": query},
                                      "id": f"c{next(_ids)}"}])


def final(text: str) -> AIMessage:
    return AIMessage(text)


def extraction(cifras=(), advertencias=()) -> AIMessage:
    return AIMessage(json.dumps({"cifras": list(cifras), "advertencias": list(advertencias)}))


class Rejected(Exception):
    """Imita el error 400 de Groq cuando rechaza una generación."""

    def __init__(self):
        super().__init__("tool_use_failed")
        self.body = {"error": {"code": "tool_use_failed",
                               "failed_generation": '{"name": "JSON", "arguments": {}}'}}


class ScriptedLLM:
    """Devuelve respuestas prefijadas (o lanza excepciones) y registra cada llamada."""

    def __init__(self, script):
        self.script = list(script)
        self.calls: list[dict] = []

    def _next(self, messages, tools, **kw):
        self.calls.append({"tools": tools, "messages": messages, **kw})
        if not self.script:
            raise AssertionError("El LLM simulado se quedó sin respuestas")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def invoke(self, messages):
        return self._next(messages, [])

    def bind_tools(self, tools, tool_choice=None, **_):
        return _Bound(self, [t["function"]["name"] for t in tools], {"tool_choice": tool_choice})

    def bind(self, **kwargs):
        return _Bound(self, [], kwargs)


class _Bound:
    def __init__(self, llm, tools, kwargs):
        self.llm, self.tools, self.kwargs = llm, tools, kwargs

    def invoke(self, messages):
        return self.llm._next(messages, self.tools, **self.kwargs)


@pytest.fixture
def env(write_csv, load):
    csv = write_csv("producto;ventas\nA;10\nB;20\nC;30\n", name="ventas.csv")
    result, runner = load(csv)
    return render_profiles(profile_tables(result, runner)), runner


def run(env, main, small=None):
    profile, runner = env
    llm = ScriptedLLM(main)
    llm_small = ScriptedLLM(small or [])
    res = run_analyst("pregunta", profile, llm, runner, llm_small)
    return res, llm, llm_small


def feedback(llm: ScriptedLLM, call: int) -> str:
    """Último mensaje de herramienta o de corrección que recibió el modelo en la llamada `call`."""
    msgs = [m for m in llm.calls[call]["messages"] if isinstance(m, (ToolMessage, HumanMessage))]
    return msgs[-1].content


def test_camino_feliz(env):
    res, llm, small = run(
        env,
        [sql("SELECT sum(ventas) AS total FROM ventas"), final("Se vendieron 60 [q1] unidades.")],
        [extraction([{"valor": 60, "query_id": "q1", "descripcion": "total vendido"}])],
    )
    assert res.status == "ok"
    assert res.answer.respuesta == "Se vendieron 60 unidades."  # texto del analista, sin marcas
    assert [(c.valor, c.query_id) for c in res.answer.cifras] == [(60, "q1")]
    assert res.llm_calls == 2
    assert [q["rows"] for q in res.queries] == [[[60]]]
    # El analista recibió el perfil (no el archivo); el modelo chico, los resultados citados.
    assert "<datos>" in llm.calls[0]["messages"][1].content
    assert llm.calls[0]["tools"] == ["ejecutar_sql"]
    assert small.calls[0]["response_format"] == {"type": "json_object"}
    assert "[q1] total" in small.calls[0]["messages"][1].content


def test_texto_de_respuesta_no_lo_reescribe_el_llm(env):
    # Aunque el modelo chico devuelva otra cosa, la respuesta es el texto del analista.
    res, _, _ = run(
        env,
        [sql("SELECT 60"), final("Total: 60 [q1].\n\nAdvertencias:\n- Hay datos provisorios.")],
        [extraction([{"valor": 60, "query_id": "q1", "descripcion": "t"}], ["Hay datos provisorios."])],
    )
    assert res.answer.respuesta == "Total: 60."
    assert res.answer.advertencias == ["Hay datos provisorios."]


def test_respuesta_sin_cifras_no_llama_al_modelo_chico(env):
    res, _, small = run(env, [final("No se puede responder con estos datos.\n\nAdvertencias:\n- Falta la columna fecha.")])
    assert res.status == "ok"
    assert res.answer.cifras == [] and res.answer.advertencias == ["Falta la columna fecha."]
    assert small.calls == []


def test_autocorreccion_ante_error_de_sql(env):
    res, llm, _ = run(
        env,
        [sql("SELECT sum(venta) FROM ventas"), sql("SELECT sum(ventas) FROM ventas"), final("60 [q2]")],
        [extraction([{"valor": 60, "query_id": "q2", "descripcion": "t"}])],
    )
    assert res.status == "ok"
    assert [q["ok"] for q in res.queries] == [False, True]
    # El error de DuckDB (con la sugerencia) llegó al modelo, junto con los intentos restantes.
    fb = feedback(llm, 1)
    assert "ventas" in fb and "te quedan 3 intento(s)" in fb


def test_respeta_maximo_de_reintentos(env):
    res, _, small = run(env, [sql("SELECT nada FROM ventas") for _ in range(10)])
    assert res.status == "sql_failed"
    assert len(res.queries) == A.MAX_SQL_RETRIES + 1  # 1 intento + 3 reintentos, ni uno más
    assert res.llm_calls == A.MAX_SQL_RETRIES + 1
    assert "nada" in res.error
    assert "No quedan más intentos" in res.messages[-1].content
    assert small.calls == []


def test_contador_de_errores_se_reinicia_tras_un_exito(env):
    # Cada respuesta tiene que ser un objeto distinto (como las de un LLM real): LangGraph
    # identifica los mensajes por id y un mismo objeto repetido se reemplazaría.
    script = [sql("SELECT x FROM ventas") for _ in range(3)] + [sql("SELECT 1")]
    script += [sql("SELECT y FROM ventas") for _ in range(3)] + [final("listo")]
    res, _, _ = run(env, script)
    assert res.status == "ok"
    assert len(res.queries) == 7


def test_sentencia_peligrosa_cuenta_como_error(env):
    res, _, _ = run(env, [sql("DROP TABLE ventas"), sql("SELECT count(*) FROM ventas"), final("listo")])
    assert res.status == "ok"
    assert "Solo se permiten consultas SELECT" in res.queries[0]["error"]
    assert res.queries[1]["rows"] == [[3]]


def test_no_puede_citar_consultas_que_no_existen(env):
    res, llm, _ = run(
        env,
        [final("Son 60 [q1]."), sql("SELECT sum(ventas) FROM ventas"), final("Son 60 [q1].")],
        [extraction([{"valor": 60, "query_id": "q1", "descripcion": "t"}])],
    )
    assert res.status == "ok"
    assert "primero consultá los datos" in feedback(llm, 1)


def test_no_puede_citar_consultas_fallidas(env):
    res, llm, _ = run(
        env,
        [sql("SELECT malo FROM ventas"), final("Es 1 [q1]"), sql("SELECT 1"), final("Es 1 [q2]")],
        [extraction([{"valor": 1, "query_id": "q2", "descripcion": "d"}])],
    )
    assert res.status == "ok"
    assert "inexistentes o fallidas: q1" in feedback(llm, 2)


def test_respuesta_vacia_se_corrige(env):
    res, llm, _ = run(env, [final(""), final("listo")])
    assert res.status == "ok"
    assert "vacía" in feedback(llm, 1)


def test_generacion_rechazada_por_el_proveedor(env):
    # Groq rechaza la generación (herramienta inexistente): no se rescata, se le avisa al modelo.
    res, llm, _ = run(env, [Rejected(), sql("SELECT 1"), final("Es 1 [q1]")],
                      [extraction([{"valor": 1, "query_id": "q1", "descripcion": "d"}])])
    assert res.status == "ok"
    assert res.format_failures == 1
    assert "formato inválido" in feedback(llm, 1)


def test_otros_errores_del_proveedor_no_se_ocultan(env):
    with pytest.raises(ConnectionError):
        run(env, [ConnectionError("sin red")])


def test_argumentos_invalidos(env):
    bad = AIMessage("", tool_calls=[{"name": "ejecutar_sql", "args": {"proposito": "p"}, "id": "x1"}])
    res, llm, _ = run(env, [bad, final("listo")])
    assert res.status == "ok"
    assert "Argumentos inválidos" in feedback(llm, 1)


def test_limite_de_consultas_obliga_a_responder(env, monkeypatch):
    monkeypatch.setattr(A, "MAX_QUERIES", 2)
    res, llm, _ = run(env, [sql("SELECT 1"), sql("SELECT 2"), final("con lo que hay")])
    assert res.status == "ok"
    assert llm.calls[0]["tools"] == ["ejecutar_sql"]
    assert llm.calls[2]["tools"] == []  # sin herramientas: tiene que responder
    assert "máximo de consultas" in feedback(llm, 2)


def test_extraccion_invalida_se_reintenta_y_luego_falla_suave(env):
    res, _, small = run(
        env,
        [sql("SELECT 60"), final("Total 60 [q1]")],
        [AIMessage("no es json"), extraction([{"valor": 60, "query_id": "q9", "descripcion": "d"}])],
    )
    assert res.status == "ok"
    assert res.answer.respuesta == "Total 60" and res.answer.cifras == []
    assert "q9" in res.structure_error
    assert len(small.calls) == A.MAX_STRUCTURE_ATTEMPTS


def test_el_llm_ve_pocas_filas(env, monkeypatch):
    monkeypatch.setattr(A, "LLM_MAX_ROWS", 2)
    res, _, _ = run(env, [sql("SELECT * FROM ventas"), final("listo")])
    assert res.queries[0]["truncated"] and len(res.queries[0]["rows"]) == 2
    assert env[1].max_rows == 200  # no se modificó el runner de quien llama
