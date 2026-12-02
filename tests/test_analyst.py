"""Tests del Analyst con LLMs simulados: se prueba el control del grafo (reintentos, límites,
validaciones), que es lo que no depende de la calidad del modelo."""

from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from analista.agents import analyst as A
from analista.agents.analyst import run_analyst
from analista.profile import profile_tables, render_profiles
from fakes import Rejected, ScriptedLLM, extraction, final, sql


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
    sent = small.calls[0]["messages"][1].content
    assert "[q1]" in sent and "total" in sent and "60" in sent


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


def test_numeros_sin_cita_se_piden_una_vez(env):
    # Caso real: el modelo calculó porcentajes "de memoria" y no los citó.
    res, llm, _ = run(
        env,
        [sql("SELECT sum(ventas) FROM ventas"), final("Total 60 [q1]; A es el 16,67 %."),
         sql("SELECT round(100.0 * 10 / 60, 2) AS pct"), final("Total 60 [q1]; A es el 16.67 % [q2].")],
        [extraction([{"valor": 60, "query_id": "q1", "descripcion": "t"},
                     {"valor": 16.67, "query_id": "q2", "descripcion": "pct"}])],
    )
    assert res.status == "ok" and res.uncited == []
    assert "no tienen cita: 16,67" in feedback(llm, 2)
    assert res.messages[-1].content.startswith("Total 60")


def test_numeros_sin_cita_persistentes_se_aceptan_y_se_informan(env):
    res, _, _ = run(
        env,
        [sql("SELECT 60"), final("Total 60 [q1], unos 7 por día."), final("Total 60 [q1], unos 7 por día.")],
        [extraction([{"valor": 60, "query_id": "q1", "descripcion": "t"}])],
    )
    assert res.status == "ok" and res.uncited == ["7"]


def test_numeros_de_la_pregunta_no_necesitan_cita(env):
    profile, runner = env
    llm = ScriptedLLM([sql("SELECT count(*) FROM ventas WHERE ventas > 15"),
                       final("Hay 2 [q1] productos con ventas mayores a 15.")])
    small = ScriptedLLM([extraction([{"valor": 2, "query_id": "q1", "descripcion": "n"}])])
    res = run_analyst("¿Cuántos productos venden más de 15?", profile, llm, runner, small)
    assert res.uncited == [] and len(llm.calls) == 2


def test_citas_en_otros_formatos_se_normalizan(env):
    # Caso real: gpt-oss citó con "【q1】" y "[**q1**]"; se marcaban como números sin cita.
    res, llm, _ = run(
        env,
        [sql("SELECT sum(ventas) AS total FROM ventas"), final("Se vendieron 60\u3010q1\u3011 y el máximo es 30[**q1**].")],
        [extraction([{"valor": 60, "query_id": "q1", "descripcion": "t"},
                     {"valor": 30, "query_id": "q1", "descripcion": "m"}])],
    )
    assert res.status == "ok" and res.uncited == []
    assert res.answer.respuesta == "Se vendieron 60 y el máximo es 30."
    assert len(llm.calls) == 2  # no hizo falta pedirle que cite


def test_tablas_citadas():
    from analista.agents.common import parse_number_variants, strip_citations, table_figures, uncited_numbers
    text = ("El total fue 60 [q1].\n| a | b |\n|---|---|\n| x | 7 |\n\n"
            "Filas negativas [q3]:\n| fecha | importe |\n|---|---|\n| 2025-04-05 | **\u2011113 643,6** |")
    # La primera tabla no está citada (la cita de la línea anterior es del 60); la segunda sí.
    assert uncited_numbers(text) == ["7"]
    assert table_figures(text) == [("113 643,6", [-113643.6], ["q3"])]
    assert parse_number_variants("1.234") == [1234.0, 1.234]
    assert parse_number_variants("855 386.60") == [855386.6]
    assert parse_number_variants("1.234.567,8") == [1234567.8]
    assert strip_citations("Límites **[q5]**: ver **tabla**") == "Límites: ver **tabla**"
    # Caso real: la cita va en la línea pegada debajo de la tabla.
    below = "| columna | Q1 |\n|---|---|\n| cantidad | 1 |\n*Estos valores provienen de la consulta* [q8]."
    assert uncited_numbers(below) == [] and table_figures(below) == [("1", [1.0], ["q8"])]


def test_tabla_sin_cita_se_atribuye_a_la_consulta_que_la_contiene():
    from analista.agents.common import cite_tables, strip_citations, uncited_numbers
    from analista.agents.critic import value_in
    queries = [{"query_id": "q1", "ok": True, "rows": [[100]]},
               {"query_id": "q2", "ok": True, "rows": [["2025-05-02", 4, 234105.84, "00159"]]}]
    text = ("Detalle del grupo repetido:\n\n| fecha | cantidad | importe | cliente |\n|---|---|---|---|\n"
            "| 2025-05-02 | 4 | 234105.84 | 00159 |")
    cited = cite_tables(text, queries, value_in)
    assert "| cliente [q2] |" in cited and uncited_numbers(cited) == []
    assert strip_citations(cited).endswith("| 2025-05-02 | 4 | 234105.84 | 00159 |")
    # Si algún número no está en ninguna consulta, la tabla queda sin cita.
    wrong = text.replace("234105.84", "243105.84")
    assert cite_tables(wrong, queries, value_in) == wrong


def test_identificadores_no_son_cifras():
    from analista.agents.common import table_figures, uncited_numbers
    # Caso real (gastos.csv): un CUIT en una tabla citada y en un texto.
    table = ("Filas con nulos [q7]:\n| fecha | cuit | importe | descuento |\n|---|---|---|---|\n"
             "| 2026-01-05 | 03-71234567-9 | **‑1500** | 5 % |")
    assert table_figures(table) == [("1500", [-1500.0], ["q7"]), ("5", [5.0], ["q7"])]
    assert uncited_numbers("Fila: 2026‑02‑28 | Taxi | 20‑12345678‑3 | 1500") == ["1500"]
