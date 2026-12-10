"""Tests del grafo completo (Planner → Analyst ⇄ Critic → Reporter) con LLMs simulados.

El modelo "grande" recibe: decisiones del Analyst, veredictos del Critic y la conclusión del
Reporter. El "chico": el plan y las extracciones de cifras. Cada test arma el guion exacto
de llamadas, así también se verifica que no haya llamadas de más.
"""

from __future__ import annotations

import pytest

from analista.agents import pipeline as P
from analista.agents.analyst import Cifra
from analista.agents.critic import value_in, verify_figures
from analista.agents.pipeline import run_pipeline
from fakes import ScriptedLLM, as_json, cifra, extraction, final, sql

APROBADO = {"aprobado": True, "problemas": [], "instrucciones": ""}


def plan(*subqs):
    return as_json({"subpreguntas": list(subqs)})


def rechazo(problema, instrucciones="corregí"):
    return as_json({"aprobado": False, "problemas": [problema], "instrucciones": instrucciones})


@pytest.fixture
def data(write_csv, load):
    csv = write_csv(
        "Producto;Ventas;Descuento\nA;10;5%\nB;20;0%\nC;30;10%\nTotal;60;\n", name="ventas.csv"
    )
    return load(csv)


def run(data, big, small, question="¿Cuánto se vendió?"):
    ingest, runner = data
    llm, llm_small = ScriptedLLM(big, "grande"), ScriptedLLM(small, "chico")
    res = run_pipeline(question, ingest, runner, llm, llm_small)
    assert llm.script == [] and llm_small.script == [], "sobraron respuestas: hubo menos llamadas de las esperadas"
    return res, llm, llm_small


def test_pregunta_simple_aprobada(data):
    res, llm, small = run(
        data,
        big=[sql("SELECT sum(ventas) AS total FROM ventas"), final("Se vendieron 60 [q1] unidades."), as_json(APROBADO)],
        small=[plan("¿Cuánto se vendió?"), extraction([cifra(60, "q1", "total")])],
    )
    assert res.plan == ["¿Cuánto se vendió?"]
    assert len(res.results) == 1 and res.results[0]["critic"].approved
    md = res.report_markdown
    assert md.startswith("# ¿Cuánto se vendió?")
    assert "Se vendieron 60 unidades." in md
    assert "## Cómo se calculó" in md and "SELECT sum(ventas)" in md
    # Las advertencias de la ingesta llegan al informe.
    assert "## Sobre los datos" in md and "Total" in md
    assert "## Advertencias" not in md
    # El revisor vio la consulta y su resultado.
    critic_prompt = llm.calls[2]["messages"][1].content
    assert "SELECT sum(ventas)" in critic_prompt and "60" in critic_prompt


def test_cifra_que_no_esta_en_el_resultado_vuelve_al_analyst_sin_gastar_llm(data):
    res, llm, _ = run(
        data,
        big=[
            sql("SELECT sum(ventas) FROM ventas"), final("Se vendieron 61 [q1]."),   # cifra mal copiada
            sql("SELECT sum(ventas) FROM ventas"), final("Se vendieron 60 [q2]."),   # segundo intento
            as_json(APROBADO),
        ],
        small=[plan("¿Cuánto se vendió?"), extraction([cifra(61, "q1")]), extraction([cifra(60, "q2")])],
    )
    first, second = res.attempts
    assert first["critic"].layer == "determinista" and not first["critic"].approved
    assert second["critic"].approved and second["revision"] == 1
    # El segundo intento del Analyst recibió la devolución del revisor.
    retry_prompt = llm.calls[2]["messages"][1].content
    assert "revisor rechazó" in retry_prompt and "61" in retry_prompt
    assert "Se vendieron 60." in res.report_markdown


def test_numero_mal_copiado_que_la_extraccion_corrige_igual_se_rechaza(data):
    """Caso real: el texto decía 11.241.222,22, el resultado 11241221,22, y la extracción (que
    copia el valor del resultado) dio el correcto. Se compara lo que dice el texto."""
    res, llm, _ = run(
        data,
        big=[
            sql("SELECT sum(ventas) * 187353.687 AS total FROM ventas"),  # 11241221.22
            final("Norte vendió 11.241.222,22 [q1]."),
            sql("SELECT sum(ventas) * 187353.687 AS total FROM ventas"),
            final("Norte vendió 11.241.221,22 [q2]."),
            as_json(APROBADO),
        ],
        small=[plan("¿Cuánto vendió Norte?"), extraction([cifra(11241221.22, "q1")]),
               extraction([cifra(11241221.22, "q2")])],
        question="¿Cuánto vendió Norte?",
    )
    first, second = res.attempts
    assert first["critic"].layer == "determinista" and "11.241.222,22" in first["critic"].problems[0]
    assert second["critic"].approved
    # La nota de revisión pide no mencionar la corrección en la respuesta.
    retry_prompt = llm.calls[2]["messages"][1].content
    assert "no ve el intento anterior" in retry_prompt and "sin mencionar correcciones" in retry_prompt


def test_el_critic_ve_las_filas_de_las_cifras_citadas_aunque_no_esten_entre_las_primeras():
    """Caso real (patentamientos del DNRPA): 2002 = 101.231 estaba en la fila 27 de una
    consulta ordenada por total; el revisor veía 15 filas y lo marcó como no respaldado."""
    from analista.agents.analyst import Respuesta
    from analista.agents.critic import CRITIC_MAX_ROWS, review

    rows = [[1990 + i, 500_000 - i * 10_000] for i in range(40)]
    rows[26] = [2002, 101231]
    query = {"query_id": "q1", "ok": True, "sql": "SELECT anio, total FROM t ORDER BY total DESC",
             "proposito": "totales por año", "columns": ["anio", "total"], "rows": rows, "truncated": False}
    text = "En 2002 se patentaron 101.231 autos [q1]."
    answer = Respuesta(respuesta="En 2002 se patentaron 101.231 autos.", texto_citado=text,
                       cifras=[Cifra(valor=101231, query_id="q1", descripcion="2002")])
    llm = ScriptedLLM([as_json(APROBADO)])
    assert review("¿2002?", "¿2002?", "perfil", answer, [query], llm).approved
    prompt = llm.calls[0]["messages"][1].content
    assert "2002 | 101231" in prompt
    assert f"(… {26 - CRITIC_MAX_ROWS} filas sin mostrar; la siguiente es la fila 27)" in prompt
    assert prompt.count(" | ") == CRITIC_MAX_ROWS + 2  # encabezado + 15 filas + la citada
    assert "(hay más filas)" in prompt


def _respuesta_de_nulos():
    """Caso real (locales en venta): la respuesta dice que en_galeria es la única columna con
    nulos, y el mismo resultado muestra direccion = 1."""
    from analista.agents.analyst import Respuesta
    query = {"query_id": "q2", "ok": True, "sql": "SELECT columna, nulos FROM (...) UNPIVOT (...)",
             "proposito": "nulos por columna", "columns": ["columna", "nulos"],
             "rows": [["en_galeria", 4520], ["direccion", 1]], "truncated": False, "preparada": True}
    text = "La columna en_galeria tiene 4.520 [q2] nulos y es la única columna con nulos."
    answer = Respuesta(respuesta=text.replace(" [q2]", ""), texto_citado=text,
                       cifras=[Cifra(valor=4520, query_id="q2", descripcion="nulos en_galeria")],
                       advertencias=["No hay nulos en ninguna otra columna."])
    return answer, query


def test_critic_liviano_revisa_el_texto_de_la_revision_estandar():
    from analista.agents.critic import review
    answer, query = _respuesta_de_nulos()
    big = ScriptedLLM([], "grande")  # el modelo principal no se usa
    small = ScriptedLLM([as_json({"aprobado": False, "problemas": ["direccion tiene 1 nulo"],
                                  "instrucciones": "Sacá 'la única columna con nulos'."})], "chico")
    res = review("¿Nulos?", "¿Hay algo raro?", "perfil", answer, [query], big, small)
    assert not res.approved and res.layer == "liviano" and res.model == "chico"
    prompt = small.calls[0]["messages"][1].content
    assert "es la única columna con nulos" in prompt and "No hay nulos en ninguna otra columna." in prompt
    assert "fila 2: columna=direccion; nulos=1" in prompt and "SELECT" not in prompt and "perfil" not in prompt


def test_critic_sin_modelo_chico_aprueba_la_revision_estandar_sin_llm():
    from analista.agents.critic import review
    answer, query = _respuesta_de_nulos()
    res = review("¿Nulos?", "¿Nulos?", "perfil", answer, [query], ScriptedLLM([], "grande"))
    assert res.approved and res.layer == "determinista"


def test_critic_liviano_con_respuesta_demasiado_larga_pasa_sin_revisar():
    from analista.agents.critic import review

    class TooLarge(Exception):
        status_code = 413

    class Fails:
        def bind(self, **_):
            return self

        def invoke(self, _):
            raise TooLarge("Request too large")

    answer, query = _respuesta_de_nulos()
    res = review("¿Nulos?", "¿Nulos?", "perfil", answer, [query], ScriptedLLM([], "grande"), Fails())
    assert res.approved and res.layer == "sin_revisar"


def test_render_queries_con_filas_extra():
    from analista.agents.common import render_queries

    q = {"query_id": "q1", "ok": True, "columns": ["n"], "rows": [[i] for i in range(10)]}
    out = render_queries([q], max_rows=2, extra_rows={"q1": {5, 9, 50}})
    assert out.split("\n")[1:] == ["n", "0", "1", "(… 3 filas sin mostrar; la siguiente es la fila 6)", "5",
                                   "(… 3 filas sin mostrar; la siguiente es la fila 10)", "9"]
    assert render_queries([q], max_rows=2).endswith("1\n(hay más filas)")


def test_rechazo_del_critic_llm_y_correccion(data):
    res, llm, _ = run(
        data,
        big=[
            sql("SELECT sum(ventas - descuento) FROM ventas"), final("Neto: 45 [q1]."),
            rechazo("descuento es un porcentaje, no un monto", "usá ventas * (1 - descuento/100)"),
            sql("SELECT sum(ventas * (1 - descuento/100)) FROM ventas"), final("Neto: 56.5 [q2]."),
            as_json(APROBADO),
        ],
        small=[plan("¿Venta neta?"), extraction([cifra(45, "q1")]), extraction([cifra(56.5, "q2")])],
        question="¿Venta neta?",
    )
    assert [a["critic"].approved for a in res.attempts] == [False, True]
    assert "usá ventas * (1 - descuento/100)" in llm.calls[3]["messages"][1].content
    assert "Neto: 56.5." in res.report_markdown
    assert "## Advertencias" not in res.report_markdown


def test_respeta_maximo_de_revisiones_y_avisa(data):
    res, llm, _ = run(
        data,
        big=[
            sql("SELECT 1"), final("Uno [q1]."), rechazo("problema A"),
            sql("SELECT 1"), final("Uno [q2]."), rechazo("problema B"),
        ],
        small=[plan("¿X?"), extraction([cifra(1, "q1")]), extraction([cifra(1, "q2")])],
        question="¿X?",
    )
    assert len(res.attempts) == P.MAX_REVISIONS + 1
    assert len(res.results) == 1  # la respuesta se conserva...
    md = res.report_markdown
    assert "Uno." in md
    assert "problema B" in md and "no se pudo corregir" in md  # ...con el problema a la vista


def test_varias_subpreguntas_con_conclusion_verificada(data):
    res, llm, _ = run(
        data,
        big=[
            sql("SELECT sum(ventas) FROM ventas"), final("Total 60 [q1]."), as_json(APROBADO),
            sql("SELECT max(ventas) FROM ventas"), final("Máximo 30 [q2]."), as_json(APROBADO),
            final("Se vendieron 60 [q1] y el mayor producto vendió 30 [q2]."),  # conclusión
        ],
        small=[
            plan("¿Total?", "¿Máximo?"),
            extraction([cifra(60, "q1")]), extraction([cifra(30, "q2")]),
            extraction([cifra(60, "q1"), cifra(30, "q2")]),
        ],
        question="Resumen de ventas",
    )
    md = res.report_markdown
    assert "Se vendieron 60 y el mayor producto vendió 30." in md
    assert "## ¿Total?" in md and "## ¿Máximo?" in md
    # La segunda subpregunta recibió la respuesta de la primera como contexto.
    assert "Total 60." in llm.calls[3]["messages"][1].content


def test_conclusion_con_cifra_falsa_se_descarta(data):
    res, _, _ = run(
        data,
        big=[
            sql("SELECT 60"), final("Total 60 [q1]."), as_json(APROBADO),
            sql("SELECT 30"), final("Máximo 30 [q2]."), as_json(APROBADO),
            final("Se vendieron 999 [q1]."),
        ],
        small=[plan("¿Total?", "¿Máximo?"), extraction([cifra(60, "q1")]), extraction([cifra(30, "q2")]),
               extraction([cifra(999, "q1")])],
        question="Resumen",
    )
    md = res.report_markdown
    assert "999" not in md
    assert "No se incluyó una conclusión general" in md


def test_conclusion_con_numeros_sin_citar_se_descarta(data):
    res, _, small = run(
        data,
        big=[
            sql("SELECT 60"), final("Total 60 [q1]."), as_json(APROBADO),
            sql("SELECT 30"), final("Máximo 30 [q2]."), as_json(APROBADO),
            final("Se vendieron unas 75 unidades en 2026."),
        ],
        small=[plan("¿Total?", "¿Máximo?"), extraction([cifra(60, "q1")]), extraction([cifra(30, "q2")])],
        question="Resumen",
    )
    assert "75" not in res.report_markdown


def test_plan_invalido_usa_la_pregunta_original(data):
    res, _, _ = run(
        data,
        big=[sql("SELECT 60"), final("60 [q1]"), as_json(APROBADO)],
        small=[as_json({"otra_cosa": 1}), as_json({"subpreguntas": []}), extraction([cifra(60, "q1")])],
    )
    assert res.plan == ["¿Cuánto se vendió?"] and res.plan_fallback


def test_analyst_fallido_no_se_revisa(data):
    big = [sql("SELECT nada FROM ventas") for _ in range(4)]
    res, _, _ = run(data, big=big, small=[plan("¿Cuánto se vendió?")])
    assert res.results[0]["status"] == "sql_failed" and res.results[0]["critic"] is None
    assert "No se pudo responder" in res.report_markdown


def test_critic_que_no_responde_json_valido(data):
    res, _, _ = run(
        data,
        big=[sql("SELECT 60"), final("60 [q1]"), final("no es json"), as_json({"aprobado": False})],
        small=[plan("¿Cuánto se vendió?"), extraction([cifra(60, "q1")])],
    )
    assert res.results[0]["critic"].layer == "sin_revisar"
    assert "no pudo ser revisada" in res.report_markdown


# ---------------------------------------------------------------------------
# Verificación determinista
# ---------------------------------------------------------------------------

def test_value_in_tolerancias():
    assert value_in(127466.35, [127466.3500001])
    assert value_in("64110.85", [64110.85])
    assert value_in(12.35, [12.3456])            # redondeo a 2 decimales
    assert not value_in(127000, [127466.35])     # redondeo grosero
    assert not value_in(5, [100, 200])
    assert value_in("Enero 2026", ["2026-01"])   # los textos no se verifican acá


@pytest.mark.parametrize("text, cell, ok", [
    ("Norte: 11.241.222,22 [q1].", 11241221.22, False),     # caso real (Render)
    ("Promedio 99.410,93 [q1].", 99409.9335694052, False),  # caso real (evaluación)
    ("Norte: 11 241 221,22 [q1].", 11241221.22, True),      # espacios finos de miles
    ("Promedio 99.409,93 [q1].", 99409.9335694052, True),   # truncado: una unidad del último decimal
    ("Centro: 14.691.898 [q1].", 14691897.65, True),        # redondeado a entero
    ("Total 1.234 [q1].", 1234, True),                      # "1.234" ambiguo: vale como mil
    ("Saldo -1.234,50 [q1].", -1234.5, True),
    ("Centro: 14,7 millones [q1].", 14691897.65, True),     # con unidad: es un redondeo
    ("Margen 12,35 % [q1].", 0.1235, True),
    ("Las 5 sucursales [q1] suman 60 [q1].", 60, True),     # números chicos: conteos del texto
    ("Fue en 2025 [q1].", 60, True),                        # años
    ("Total 6.000 [q1, q2].", 6000, True),                  # cita doble
])
def test_verify_written(text, cell, ok):
    from analista.agents.critic import verify_written

    queries = [{"query_id": "q1", "ok": True, "rows": [[cell]]}, {"query_id": "q2", "ok": True, "rows": [[1]]}]
    assert (verify_written(text, queries) == []) is ok


def test_verify_written_no_mira_las_tablas_citadas():
    from analista.agents.critic import verify_written

    text = "Por sucursal [q1]:\n| Sucursal | Total |\n|---|---|\n| Norte | 11.241.222,22 |\n"
    assert verify_written(text, [{"query_id": "q1", "ok": True, "rows": [["Norte", 1.0]]}]) == []


def test_verify_figures_detecta_consulta_inexistente_y_fallida():
    queries = [{"query_id": "q1", "ok": True, "rows": [[10]], "columns": ["x"]},
               {"query_id": "q2", "ok": False, "rows": [], "columns": []}]
    assert verify_figures([Cifra(valor=10, query_id="q1", descripcion="d")], queries) == []
    problems = verify_figures([Cifra(valor=10, query_id="q2", descripcion="d"),
                               Cifra(valor=10, query_id="q7", descripcion="d")], queries)
    assert len(problems) == 2


def test_uncited_numbers():
    from analista.agents.common import uncited_numbers as u
    text = (
        "El total es 127 466,35 [q2].\n"
        "| Librería | 15 755,50 [q1] | 12,36 % |\n"
        "Un gasto del 14-02-2026 superior a 40 000 de 45.120,75 [q3] en 2026.\n"
        "Advertencias:\n- Incluye un reintegro de -1 500.\n- El total 127.466,35 coincide."
    )
    # 12,36 y 1 500 no tienen cita; 40 000 está en la pregunta; 127.466,35 ya se citó;
    # la fecha y el año no cuentan.
    assert u(text, exempt="gastos superiores a 40.000") == ["12,36", "1 500"]
    assert u("Son 60 [q1, q2] y 3 [q2].") == []
    assert u("| Librería | 12.3605 % [q5] |\n| Viáticos | 2.1574 % [q5] |") == []  # no partir decimales largos
    assert u("Son 1.234,56 y 12.3605") == ["1.234,56", "12.3605"]


def test_pedido_de_cita_demasiado_grande_acepta_la_respuesta_anterior(data):
    """Caso real (locales en venta): pedir la cita de un número reenvió toda la conversación,
    con una tabla larga, y Groq la rechazó por pasar de 8.000 tokens (413). Se perdía la
    pregunta entera; ahora queda la respuesta anterior con el número avisado."""
    class TooLarge(Exception):
        status_code = 413

    res, _, _ = run(
        data,
        big=[sql("SELECT 60"), final("Total 60 [q1], unos 7 por día."), TooLarge("Request too large"),
             as_json(APROBADO)],
        small=[plan("¿Cuánto se vendió?"), extraction([cifra(60, "q1")])],
    )
    assert res.results[0]["status"] == "ok"
    assert "Total 60, unos 7 por día." in res.report_markdown
    assert "no se pudieron verificar contra una consulta: 7" in res.report_markdown


def test_numeros_sin_cita_llegan_al_informe(data):
    res, _, _ = run(
        data,
        big=[sql("SELECT 60"), final("Total 60 [q1], unos 7 por día."), final("Total 60 [q1], unos 7 por día."),
             as_json(APROBADO)],
        small=[plan("¿Cuánto se vendió?"), extraction([cifra(60, "q1")])],
    )
    assert "no se pudieron verificar contra una consulta: 7" in res.report_markdown


def test_uncited_numbers_ignora_fechas_y_meses():
    from analista.agents.common import uncited_numbers as u
    # Caso real: "2026‑01" (con guion no separable) se tomaba como los números "01", "02"...
    text = "| 2026\u201101 | Librería | 11 728,23 [q4] |\n| 2026-02 | Gas | 3 069 [q4] |\nEn 03/2026 y el 05/01/2026."
    assert u(text) == []
    assert u("Subió en 2026-03 a 12,5 %.") == ["12,5"]


def test_un_anio_no_se_queda_con_la_cita_del_numero_anterior():
    from analista.agents.common import uncited_numbers as u, written_figures as w
    # Caso de la evaluación: la cita quedaba después del año y el 150 salía "sin verificar".
    text = "Hay 150 clientes distintos que compraron en el año 2025 [ q1 ]."
    assert u(text) == []
    assert w(text, min_digits=1) == [("150", [(150.0, 0)], ["q1"])]
    assert u("Fueron 100 en 2024 y 200 en 2025 [q1].") == ["100"]


def test_normalize_citations_no_toca_enlaces():
    from analista.agents.common import normalize_citations as n
    assert n("Ver [informe](https://x.org/q1).") == "Ver [informe](https://x.org/q1)."
    assert n("60 [y proviene de la consulta **q9**]") == "60 [q9]"
    assert n("[nota sin cita]") == "[nota sin cita]"



def test_pregunta_exploratoria_usa_la_revision_estandar(data):
    # La revisión estándar ya trae sus consultas: el Analyst no escribe SQL, solo explica.
    limites = "Límites de Tukey [q8]:\n| columna | Q1 | Q3 |\n|---|---|---|\n| ventas | 15 | 25 |"
    res, llm, _ = run(
        data,
        big=[
            # Sin revisión con el modelo principal: solo citan consultas preparadas.
            final("No hay filas repetidas [q1]."),
            final("Hay 0 [q2] valores nulos."),
            final("No hay valores negativos [q5]."),
            final(limites),
            final("Hay 0 [q2] nulos."),  # conclusión
        ],
        # Con cifras de consultas preparadas, el texto lo revisa el modelo chico (capa liviana).
        small=[as_json({"exploratoria": True, "subpreguntas": ["¿Algo improvisado?"]}),
               # Sin extracción con LLM: las cifras de consultas preparadas las lee el código.
               as_json(APROBADO), as_json(APROBADO), as_json(APROBADO), as_json(APROBADO)],
        question="¿Hay algo raro?",
    )
    assert "¿Algo improvisado?" not in res.plan and len(res.plan) == 4
    assert "duplicadas" in res.plan[0] and "nulos" in res.plan[1] and "Tukey" in res.plan[3]
    assert "ventas y descuento" in res.plan[2]  # solo columnas numéricas; producto no
    # Las consultas venían ejecutadas y no se grafican.
    assert all(q.get("graficable") is False for a in res.attempts for q in a["queries"])
    assert "ya se ejecutaron" in llm.calls[0]["messages"][1].content
    # La tabla que copió el Analyst se cambió por la que arma el informe, con el resultado entero.
    tukey = res.results[3]
    assert "{{tabla q8}}" in tukey["answer"].respuesta and "| ventas |" not in tukey["answer"].respuesta
    assert "{{tabla" not in res.report_markdown and "| ventas | 15 | 25 | 10 |" in res.report_markdown
    assert tukey["critic"].approved and tukey["critic"].layer == "liviano" and res.charts == []
    assert "SELECT" not in llm.calls[0]["messages"][1].content.split("ya se ejecutaron")[1]


def test_celda_de_tabla_mal_copiada_la_rechaza_la_verificacion(data):
    mal = "Límites [q1]:\n| columna | Q1 |\n|---|---|\n| ventas | 16 |"
    bien = "Límites [q2]:\n| columna | Q1 |\n|---|---|\n| ventas | 15 |"
    sql_q1 = "SELECT quantile_cont(ventas, 0.25) AS q1 FROM ventas"
    res, _, _ = run(
        data,
        big=[sql(sql_q1), final(mal), as_json(APROBADO), sql(sql_q1), final(bien), as_json(APROBADO)][:2]
        + [sql(sql_q1), final(bien), as_json(APROBADO)],
        small=[plan("¿Cuartiles?"), extraction([]), extraction([])],
        question="¿Cuartiles?",
    )
    first, second = res.attempts
    assert first["critic"].layer == "determinista" and "16" in first["critic"].problems[0]
    assert second["critic"].approved


def test_revision_estandar_sin_columnas_numericas():
    from analista.agents.review import standard_review
    from analista.ingest import ColumnInfo, TableInfo
    t = TableInfo("clientes", "c.csv", [ColumnInfo("nombre", "Nombre", "text")], 3)
    checks = standard_review([t])
    assert [len(c["consultas"]) for c in checks] == [1, 3]  # duplicados; nulos (conteo y filas) y categorías raras


# ---------------------------------------------------------------------------
# "Cómo se calculó" para quien no sabe SQL
# ---------------------------------------------------------------------------

def test_como_se_calculo_explica_en_palabras_y_muestra_el_resultado(data):
    explicacion = "Suma las ventas de todos los productos, sin la fila de Total."
    res, llm, _ = run(
        data,
        big=[sql("SELECT producto, ventas FROM ventas ORDER BY ventas DESC",
                 proposito="Ventas de cada producto", explicacion=explicacion),
             final("El que más vendió fue C, con 30 [q1]."), as_json(APROBADO)],
        small=[plan("¿Cuánto se vendió?"), extraction([cifra(30, "q1", "ventas de C")])],
    )
    md = res.report_markdown
    calc = md[md.index("## Cómo se calculó"):]
    # Título, explicación, resultado y SQL, en ese orden.
    order = [calc.index(s) for s in ("**q1**: Ventas de cada producto", explicacion, "Resultado:", "```sql")]
    assert order == sorted(order)
    assert "| producto | ventas |" in calc and "| C | 30 |" in calc
    # El Critic ve la explicación junto al SQL, para controlar que digan lo mismo.
    critic_prompt = llm.calls[2]["messages"][1].content
    assert f"explicación para el usuario: {explicacion}" in critic_prompt


def test_resultado_largo_muestra_las_primeras_filas():
    from analista.agents.reporter import RESULT_ROWS, _query_block
    q = {"query_id": "q1", "proposito": "Ventas por día", "explicacion": "", "sql": "SELECT 1",
         "columns": ["dia", "total"], "rows": [[i, i * 10] for i in range(12)], "truncated": False}
    block = "\n".join(_query_block(q))
    assert f"Resultado (primeras {RESULT_ROWS} filas de 12):" in block
    assert block.count("\n| ") == RESULT_ROWS + 2  # encabezado, separador y filas
    vacia = "\n".join(_query_block({**q, "rows": []}))
    assert "Resultado: ninguna fila." in vacia


def test_valores_del_resultado_en_formato_argentino():
    from datetime import date, datetime
    from decimal import Decimal

    from analista.agents.reporter import _human
    assert _human(17425700) == "17.425.700"
    assert _human(41200000.5) == "41.200.000,50"
    assert _human(Decimal("15755.50")) == "15.755,50"
    assert _human(2025) == "2025"  # un año no parece un monto
    assert _human(12.345) == "12,35"
    assert _human(0.004) == "0,004"
    assert _human(-1500.0) == "-1500"
    assert _human(None) == "(vacío)"
    assert _human(date(2026, 1, 5)) == "05/01/2026"
    assert _human(datetime(2026, 1, 5)) == "05/01/2026"
    assert _human("Mercado Libre") == "Mercado Libre"


def test_revision_estandar_trae_explicaciones_escritas_a_mano():
    from analista.agents.review import standard_review
    from analista.ingest import ColumnInfo, TableInfo
    t = TableInfo("gastos", "g.csv", [ColumnInfo("rubro", "Rubro", "text"), ColumnInfo("importe", "Importe", "float")], 10)
    consultas = [q for c in standard_review([t]) for q in c["consultas"]]
    assert len(consultas) == 7  # con una sola columna numérica no hay pares que comparar
    for q in consultas:
        assert q["explicacion"] and "SELECT" not in q["explicacion"], q["proposito"]


def test_contexto_sin_respuestas_anteriores_en_la_revision_estandar_y_recortadas_en_las_demas():
    """Caso real (locales en venta): las respuestas anteriores completas llevaron un pedido a
    más de 8.000 tokens, el máximo de Groq en el plan gratuito."""
    from analista.agents.analyst import Respuesta

    larga = "| fila | " + "x" * 3000
    state = {"question": "¿Hay algo raro?", "results": [
        {"question": "¿Duplicados?", "answer": Respuesta(respuesta=larga, cifras=[])}]}
    revision = P._context({**state, "preloaded": [[{"sql": "SELECT 1"}]] * 2}, "¿Nulos?")
    assert "Respuestas ya obtenidas" not in revision and "¿Hay algo raro?" in revision
    otra = P._context({**state, "preloaded": []}, "¿Y el máximo?")
    assert "Respuestas ya obtenidas" in otra and "(…)" in otra
    assert len(otra) < P.MAX_CONTEXT_ANSWER_CHARS + 300


def _answered(n_cells: int):
    from analista.agents.analyst import Respuesta

    cells = [Cifra(valor=i, query_id="q1", descripcion=f"celda de tabla: {i}") for i in range(n_cells)]
    answer = Respuesta(respuesta="| a |\n" + "| 1 |\n" * 2000, cifras=[Cifra(valor=2, query_id="q1", descripcion="grupos"), *cells])
    query = {"query_id": "q1", "ok": True, "sql": "SELECT 2", "proposito": "p", "columns": ["n"], "rows": [[2]]}
    return [{"question": f"¿Sub {i}?", "status": "ok", "answer": answer, "queries": [query], "critic": None}
            for i in range(4)]


def test_conclusion_recortada_sin_celdas_de_tablas():
    """Caso real (locales, "¿hay algo raro?"): el pedido de la conclusión superó 8.000 tokens."""
    from analista.agents.reporter import build_report

    llm = ScriptedLLM([final("Hay 2 [q1] grupos repetidos.")])
    rep = build_report("¿Hay algo raro?", _answered(200), [], llm, ScriptedLLM([extraction([cifra(2, "q1")])]))
    prompt = llm.calls[0]["messages"][1].content
    assert len(prompt) < 4 * 1600 and "celda de tabla" not in prompt and "grupos: 2 [q1]" in prompt
    assert rep.conclusion is not None


def test_conclusion_demasiado_grande_se_omite_sin_cortar_el_informe():
    from analista.agents.reporter import build_report

    class TooLarge(Exception):
        status_code = 413

    rep = build_report("¿Hay algo raro?", _answered(0), [], ScriptedLLM([TooLarge("Request too large")]), ScriptedLLM([]))
    assert rep.conclusion is None and "demasiado largas para resumirlas" in rep.markdown


DUPLICADOS = {"query_id": "q1", "ok": True, "columns": ["direccion", "comuna", "veces", "grupos_repetidos"],
              "rows": [["ARMENIA 2031", 14, 3, 46], ["PASTEUR 700", 3, 2, 46], ["CORDOBA 469", 1, 2, 46]]}


def test_tabla_con_una_columna_corrida_se_rechaza():
    """Caso real (locales en venta): la comuna (14) quedó en "veces"; cada número estaba en algún
    lugar del resultado y la tabla pasaba la verificación por celda."""
    from analista.agents.critic import verify_table_rows

    corrida = ("Filas duplicadas [q1]:\n| direccion | comuna | veces |\n|---|---|---|\n"
               "| ARMENIA 2031 |  | 14 |\n| PASTEUR 700 |  | 3 |\n| CORDOBA 469 |  | 1 |\n")
    (problem,) = verify_table_rows(corrida, [DUPLICADOS])
    assert "3 de 3 filas" in problem and "veces: 14" in problem
    bien = ("Filas duplicadas:\n| direccion | comuna | **veces** [q1] |\n|---|---|---|\n"
            "| ARMENIA 2031 | 14 | 3 |\n| PASTEUR 700 | 3 | **2** |\n")
    assert verify_table_rows(bien, [DUPLICADOS]) == []
    # Encabezados que no son columnas de la consulta: queda la verificación celda por celda.
    otros = "Duplicados [q1]:\n| Dirección | Repeticiones |\n|---|---|\n| ARMENIA 2031 | 14 |\n"
    assert verify_table_rows(otros, [DUPLICADOS]) == []


def test_la_cantidad_de_filas_de_un_resultado_es_un_dato():
    """Caso real: "0 filas con negativos" citando una consulta sin filas se rechazaba."""
    from analista.agents.critic import verify_written

    vacia = {"query_id": "q6", "ok": True, "columns": ["x"], "rows": [], "truncated": False}
    assert verify_figures([Cifra(valor=0, query_id="q6", descripcion="filas con negativos")], [vacia]) == []
    tres = {**vacia, "rows": [[1], [1], [1]]}
    assert verify_figures([Cifra(valor=3, query_id="q6", descripcion="filas")], [tres]) == []
    assert verify_figures([Cifra(valor=4, query_id="q6", descripcion="filas")], [tres]) != []
    # Un resultado truncado no dice cuántas filas hay en total.
    assert verify_figures([Cifra(valor=3, query_id="q6", descripcion="f")], [{**tres, "truncated": True}]) != []
    many = {**vacia, "rows": [[1]] * 1234}
    assert verify_written("Hay 1.234 [q6] filas.", [many]) == []


def test_tabla_con_textos_reformateados_pasa():
    """Caso real (falso positivo evitado): "propiedads antig" en el resultado, "propiedads, antig" en la tabla."""
    from analista.agents.critic import verify_table_rows

    q = {"query_id": "q1", "ok": True, "columns": ["direccion", "antig", "columnas_fuera_de_rango"],
         "rows": [["Corrientes 3600", 88, "propiedads antig"]]}
    text = "Extremos [q1]:\n| direccion | antig | columnas_fuera_de_rango |\n|---|---|---|\n| **CORRIENTES 3600** | **88** | propiedads, antig |\n"
    assert verify_table_rows(text, [q]) == []


def _review_results(load, write_csv, csv: str) -> dict[str, list]:
    """Corre la revisión estándar sobre un CSV y devuelve {propósito: filas del resultado}."""
    from analista.agents.review import standard_review

    ingest, runner = load(write_csv(csv))
    out = {}
    for check in standard_review(ingest.tables):
        for q in check["consultas"]:
            res = runner.run(q["sql"])
            assert res.ok, (q["proposito"], res.error)
            out[q["proposito"]] = [dict(zip(res.columns, r)) for r in res.rows]
    return out


def _csv(header: str, rows: list[str]) -> str:
    return "\n".join([header, *rows]) + "\n"


def _find(results: dict, start: str) -> list:
    return next(rows for p, rows in results.items() if p.startswith(start))


def test_revision_estandar_columnas_que_no_aplicaron_la_conversion(load, write_csv):
    """Caso real (locales en venta): en 2.024 filas el precio por m² en pesos era igual al de
    dólares; en las demás, pesos = dólares × la cotización (63 a 82)."""
    rows = [f"{u};{u * (63 + i % 20)};{i % 7}" for i, u in enumerate(range(1000, 1100))]
    rows += [f"{u};{u};1" for u in range(2000, 2010)]  # sin convertir
    out = _review_results(load, write_csv, _csv("usdm2;pesosm2;antig", rows))
    (par,) = _find(out, "Columnas de")
    # La relación escrita entera: con dos columnas sueltas, el Analyst la leyó al revés.
    assert par["relacion_habitual"].startswith("pesosm2 = usdm2 × 7") and par["filas_iguales"] == 10
    assert par["relacion_habitual"].endswith(str(par["factor_habitual"]).replace(".", ","))
    iguales = next(r for p, r in out.items() if "donde esas columnas son iguales" in p)
    assert len(iguales) == 10 and iguales[0]["columnas_iguales"] == "usdm2=pesosm2"


def test_revision_estandar_nulos_una_fila_por_columna_y_las_combinaciones_raras_primero(load, write_csv):
    """Caso real (locales en venta): en una fila con una columna por columna, "1 | 0 | … | 4520",
    el Analyst y los revisores no vieron el 1 de direccion; y entre las 20 filas listadas, todas
    sin en_galeria, no estaba la única sin direccion."""
    rows = [f"Calle {i};;{i}" for i in range(30)] + [";SI;99"] + [f"Calle {i};NO;{i}" for i in range(10)]
    out = _review_results(load, write_csv, _csv("direccion;en_galeria;antig", rows))
    assert _find(out, "Valores nulos por columna") == [
        {"columna": "en_galeria", "nulos": 30, "porcentaje": 73.17},
        {"columna": "direccion", "nulos": 1, "porcentaje": 2.44},
    ]
    filas = _find(out, "Filas de")
    assert filas[0]["columnas_vacias"] == "direccion" and filas[0]["filas_con_nulos"] == 31
    assert {f["columnas_vacias"] for f in filas[1:]} == {"en_galeria"} and "__r" not in filas[0]


def test_revision_estandar_no_marca_igualdades_normales(load, write_csv):
    # importe = precio × cantidad: con cantidad 1 son iguales, y eso está bien (el factor varía).
    rows = [f"{p};{1 + i % 4};{p * (1 + i % 4)}" for i, p in enumerate(range(100, 300))]
    out = _review_results(load, write_csv, _csv("precio;cantidad;importe", rows))
    assert _find(out, "Columnas de") == []


def test_revision_estandar_categoria_casi_unica(load, write_csv):
    rows = ["SI"] * 20 + ["NO"] * 60 + ["S1"]
    out = _review_results(load, write_csv, _csv("en_galeria;n", [f"{v};{i}" for i, v in enumerate(rows)]))
    (rara,) = _find(out, "Categorías")
    assert (rara["columna"], rara["valor"], rara["veces"]) == ("en_galeria", "S1", 1)
    assert rara["valores_frecuentes"].startswith("NO (60), SI (20)")


def test_revision_estandar_extremos_sin_cola_larga_y_los_mas_alejados_primero(load, write_csv):
    # antig: casi todo 0 y muchos valores altos normales (cola larga). monto: dos extremos.
    # antig: 60 % en 0, 30 % en 10 y 10 % entre 45 y 94 (Q1 = 0, Q3 = 10: el límite es 40).
    rows = [f"{(0, 0, 0, 0, 0, 0, 10, 10, 10, 45 + i % 50)[i % 10]};{1000 + i % 50}" for i in range(400)]
    rows[10] = "0;5000"
    rows[20] = "0;90000"
    out = _review_results(load, write_csv, _csv("antig;monto", rows))
    limites = {r["columna"]: r for r in _find(out, "Límites")}
    assert limites["antig"]["se_listan"] == "no: cola larga" and limites["monto"]["se_listan"] == "sí"
    extremos = next(r for p, r in out.items() if "fuera de los límites" in p)
    assert [r["monto"] for r in extremos] == [90000, 5000]
    assert all(r["columnas_fuera_de_rango"] == "monto" for r in extremos)


def test_el_critic_no_recibe_el_sql_de_las_consultas_preparadas():
    from analista.agents.common import render_queries

    q = {"query_id": "q1", "ok": True, "proposito": "p", "sql": "SELECT larguísimo", "columns": ["n"], "rows": [[1]]}
    assert "SELECT larguísimo" in render_queries([q], with_sql=True)
    assert "SELECT larguísimo" not in render_queries([{**q, "preparada": True}], with_sql=True)


# ---------------------------------------------------------------------------
# Tablas que inserta el informe (revisión estándar)
# ---------------------------------------------------------------------------

def _preparada(qid: str, rows: list, **extra) -> dict:
    return {"query_id": qid, "ok": True, "sql": "SELECT 1", "proposito": f"Listado {qid}", "truncated": False,
            "columns": ["direccion", "comuna", "veces", "grupos"], "rows": rows, "preparada": True,
            "totales": ["grupos"], **extra}


LOCALES = [["ARMENIA 2031", 14, 3, 46], ["PASTEUR 700", 3, 2, 46]]


def test_marcas_de_tabla_en_sus_variantes():
    from analista.agents.common import normalize_citations, normalize_table_marks, table_ids, uncited_numbers

    for raw in ("{{tabla q1}}", "{tabla q1}", "[tabla q1]", "**{{Tabla: q1}}**", "{{tabla [q1]}}", "\u3010tabla q1\u3011"):
        text = normalize_citations(normalize_table_marks(f"Filas repetidas: {raw}. Fin."))
        assert table_ids(text) == ["q1"] and "\n{{tabla q1}}\n" in text and uncited_numbers(text) == [], raw
    assert table_ids(normalize_table_marks("{{tabla q1, q2}}")) == ["q1", "q2"]
    assert normalize_table_marks("Hay 3 [q1] en la tabla [q2].") == "Hay 3 [q1] en la tabla [q2]."


def test_tabla_copiada_de_una_consulta_preparada_se_cambia_por_la_marca():
    from analista.agents.common import replace_copied_tables

    tabla = "| direccion | veces |\n|---|---|\n| ARMENIA 2031 | 14 |"
    text = f"Repetidas [q1]:\n{tabla}\n\nFin."
    assert replace_copied_tables(text, [_preparada("q1", LOCALES)]).split() == \
        ["Repetidas", "[q1]:", "{{tabla", "q1}}", "Fin."]
    # De una consulta propia del Analyst: queda y la verifica el Critic.
    assert replace_copied_tables(text, [_preparada("q1", LOCALES, preparada=False)]) == text


def test_tablas_sin_ubicar_van_antes_de_las_advertencias_y_sin_repetir():
    from analista.agents.common import settle_table_marks

    qs = [_preparada("q1", LOCALES), _preparada("q2", []), _preparada("q3", LOCALES)]
    out = settle_table_marks("Hay repetidas.\n\n{{tabla q1}}\n\n{{tabla q1}}\n\n{{tabla q2}}\n\nAdvertencias:\n- Ojo.", qs)
    assert out == "Hay repetidas.\n\n{{tabla q1}}\n\n{{tabla q3}}\n\nAdvertencias:\n- Ojo."


def test_el_informe_inserta_la_tabla_con_el_total_en_el_titulo():
    from analista.agents.analyst import Respuesta
    from analista.agents.reporter import build_report

    text = "Hay 46 [q1] grupos.\n\n{{tabla q1}}"
    answer = Respuesta(respuesta=text.replace(" [q1]", ""), cifras=[], texto_citado=text)
    md = build_report("¿Repetidas?", [{"question": "¿Repetidas?", "status": "ok", "answer": answer, "critic": None,
                                       "queries": [_preparada("q1", LOCALES)]}], []).markdown
    assert "**Listado q1** (se muestran 2 de 46):\n\n| direccion | comuna | veces |\n| --- | --- | --- |\n" \
           "| ARMENIA 2031 | 14 | 3 |\n| PASTEUR 700 | 3 | 2 |" in md
    assert "Resultado: es la tabla que está en la respuesta." in md and md.count("PASTEUR") == 1


def test_de_un_listado_preparado_los_modelos_ven_las_primeras_filas():
    from analista.agents.common import LISTED_ROWS, render_queries

    rows = [[f"Calle {i}", 1, 2, 50] for i in range(50)]
    out = render_queries([_preparada("q1", rows)], max_rows=50)
    assert out.count("Calle") == LISTED_ROWS and out.endswith("(hay más filas)")
    assert render_queries([_preparada("q1", rows, totales=[])], max_rows=50).count("Calle") == 50


def test_la_nota_de_revision_no_arrastra_ids_de_tablas_ni_sql_preparado():
    from analista.agents.analyst import Respuesta
    from analista.agents.critic import CriticResult

    answer = Respuesta(respuesta="Hay repetidas.\n\n{{tabla q1}}", cifras=[])
    note = P._revision_note({"answer": answer, "queries": [_preparada("q1", LOCALES)]},
                            CriticResult(False, "liviano", ["p"]))
    assert "q1" not in note and "SELECT" not in note and "(tabla)" in note


def test_revision_estandar_duplicados_con_los_dos_totales(load, write_csv):
    out = _review_results(load, write_csv, _csv("a;b", ["x;1"] * 3 + ["y;2"] * 2 + ["z;3"]))
    dup = _find(out, "Grupos de")
    assert [(r["a"], r["veces"], r["grupos_repetidos"], r["filas_repetidas"]) for r in dup] == [("x", 3, 2, 5), ("y", 2, 2, 5)]


# ---------------------------------------------------------------------------
# Citas que pone el código en la revisión estándar
# ---------------------------------------------------------------------------

LIMITES = {"query_id": "q1", "ok": True, "preparada": True, "sql": "", "proposito": "Límites", "truncated": False,
           "columns": ["columna", "filas_fuera", "porcentaje"], "rows": [["usdm2", 89, 1.4], ["antig", 705, 10.7]]}


def test_auto_cite_cita_lo_que_esta_en_una_consulta_preparada():
    from analista.agents.common import auto_cite

    out = auto_cite("**705** filas (10,7 %) en antig y 1,3 % en otra.", [LIMITES])
    assert out == "**705 [q1]** filas (10,7 [q1] %) en antig y 1,3 % en otra."
    # Lo que ya tiene cita, lo exento y las tablas no se tocan; una consulta del Analyst no cuenta.
    for text in ("Hay 705 [q1] filas.", "| antig | 705 |", "| a |\n| 89 |"):
        assert auto_cite(text, [LIMITES]) == text
    assert auto_cite("Más de 89 filas.", [LIMITES], exempt="89") == "Más de 89 filas."
    assert auto_cite("Hay 705 filas.", [{**LIMITES, "preparada": False}]) == "Hay 705 filas."


def test_auto_cite_un_numero_chico_no_se_busca_entre_los_datos_de_las_filas():
    from analista.agents.common import auto_cite

    q = _preparada("q1", [["ARMENIA 2031", 14, 3, 46], ["PASTEUR 700", 98765, 2, 46]], calculadas=["veces"])
    # 14 es la comuna de una fila, no un dato del resumen; 46 y 3 los calcula la consulta.
    assert auto_cite("46 grupos, hasta 3 veces, 14 casos y 98.765.", [q]) == \
        "46 [q1] grupos, hasta 3 [q1] veces, 14 casos y 98.765 [q1]."


def test_auto_cite_conteos_en_texto_y_consultas_sin_filas():
    from analista.agents.common import auto_cite
    from analista.agents.critic import verify_written

    raras = {**LIMITES, "query_id": "q4", "columns": ["valor", "frecuentes"], "rows": [["S1", "NO (1886), SI (168)"]],
             "conteos_en_texto": ["frecuentes"]}
    vacia = _preparada("q5", [])
    out = auto_cite("NO aparece 1\u202f886 veces; hay 0 negativos.", [raras, vacia])
    assert out == "NO aparece 1\u202f886 [q4] veces; hay 0 [q5] negativos."
    assert verify_written(out, [raras, vacia]) == []


def test_cifras_de_consultas_preparadas_se_leen_sin_modelo():
    from analista.agents.analyst import structure_answer

    text = "Hay 705 [q1] filas (10,7 [q1] %), 999 [q1] raras; las primeras 8 [q1]."
    answer, error, tokens = structure_answer(text, [LIMITES], ScriptedLLM([]), exempt="primeras 8 filas")
    assert error is None and tokens == {}
    assert [c.valor for c in answer.cifras] == [705, 10.7, 999.0]
    (problem,) = verify_figures(answer.cifras, [LIMITES])
    assert "999" in problem


def test_consulta_sin_filas_lo_dice():
    from analista.agents.common import render_queries

    assert render_queries([_preparada("q1", [])], with_purpose=True).endswith("(ninguna fila)")


def test_una_tabla_repetida_se_lleva_la_linea_que_la_anuncia():
    from analista.agents.common import settle_table_marks, strip_citations

    out = settle_table_marks("{{tabla q1}}\n\nHay 46.\n\nAlgunos ejemplos son:\n\n{{tabla q1}}", [_preparada("q1", LOCALES)])
    assert out == "{{tabla q1}}\n\nHay 46."
    assert strip_citations("Superan el límite ([q1]).") == "Superan el límite."
