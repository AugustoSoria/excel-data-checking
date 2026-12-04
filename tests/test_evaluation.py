"""Evaluación: generador sintético, corrección, caché, trayectorias y resumen."""

from __future__ import annotations

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from analista.evaluation.cache import SQLiteLLMCache
from analista.evaluation.cases import build_cases, grade, written_numbers
from analista.evaluation.run import (
    EvalReport, RunRecord, _run_case, _trajectory, summary_markdown,
)
from analista.evaluation.synthetic import OUTLIER_CANTIDAD, generate
from analista.ingest import ingest_file
from analista.sql_tool import SQLRunner
from fakes import ScriptedLLM, as_json, cifra, extraction, final, sql


@pytest.fixture(scope="module")
def ds(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("synth"))


def case(ds, cid):
    return next(c for c in build_cases(ds.verdad, ds.anomalias) if c.id == cid)


# ---------------------------------------------------------------------------
# Generador
# ---------------------------------------------------------------------------

def test_es_reproducible(ds, tmp_path):
    assert generate(tmp_path).verdad == ds.verdad


def test_patrones_plantados(ds):
    # Las anomalías no deben decidir las respuestas de las otras preguntas.
    v = ds.verdad
    assert v["mes_top"] == "junio"                       # estufas en invierno
    assert v["producto_mayor_crecimiento"] == "Auriculares"
    assert v["sucursal_top"] == "Centro"


def test_la_ingesta_reproduce_las_respuestas_correctas(ds, tmp_path):
    """Si la ingesta leyera mal el archivo sucio, toda la evaluación estaría mal calibrada."""
    result = ingest_file(ds.path, tmp_path / "v.duckdb")
    t = result.tables[0]
    assert t.row_count == ds.verdad["filas"]
    assert {c.name: c.kind for c in t.columns}["codigo_cliente"] == "text"  # ceros a la izquierda
    with SQLRunner(result.db_path) as r:
        total, neto, ticket, clientes = r.run(
            "SELECT round(sum(importe), 2), round(sum(importe * (1 - descuento / 100)), 2), "
            "round(avg(importe), 2), count(DISTINCT codigo_cliente) FROM ventas_2025").rows[0]
        top = r.run("SELECT sucursal FROM ventas_2025 WHERE sucursal IS NOT NULL "
                    "GROUP BY 1 ORDER BY sum(importe) DESC LIMIT 1").rows[0][0]
        nulls = r.run("SELECT count(*) - count(sucursal) FROM ventas_2025").rows[0][0]
        outlier = r.run(f"SELECT count(*) FROM ventas_2025 WHERE cantidad = {OUTLIER_CANTIDAD}").rows[0][0]
    assert (total, neto, ticket, clientes) == (
        ds.verdad["total_importe"], ds.verdad["neto_descuentos"], ds.verdad["ticket_promedio"],
        ds.verdad["clientes_distintos"])
    assert top == ds.verdad["sucursal_top"]
    assert nulls >= 1 and outlier == 1


# ---------------------------------------------------------------------------
# Corrección
# ---------------------------------------------------------------------------

def test_numerico_compara_el_numero_escrito_y_citado(ds):
    c = case(ds, "ticket")
    exact = ds.verdad["ticket_promedio"]

    def ar(v, dec=2):  # formato argentino, como lo escribe el Analyst
        return f"{v:,.{dec}f}".replace(",", "§").replace(".", ",").replace("§", ".")

    def g(text):
        return grade(c, text, written_numbers(text))

    assert g(f"El promedio fue {ar(exact)} [q1].").correcto
    assert g(f"El promedio fue {ar(exact, 0)} [q1].").correcto            # redondeado
    assert grade(c, "t", [(exact + 0.0036, 4)]).correcto  # el valor exacto (99.409,9336) contra lo esperado redondeado
    assert not g(f"El promedio fue {ar(exact + 1)} [q1].").correcto        # mal copiado (caso real)
    assert not g(f"El promedio fue {ar(exact)}.").correcto                 # sin cita no cuenta
    assert not grade(c, "texto", [(exact * 1.0005, 2)]).correcto           # ya no hay 0,1 % de tolerancia


def test_categoria_primera_opcion_mencionada(ds):
    c = case(ds, "sucursal")
    assert grade(c, "La que más vendió fue Centro, seguida de Norte.", []).correcto
    assert not grade(c, "Norte vendió más que Centro.", []).correcto
    m = case(ds, "mes")
    assert grade(m, "El mes de mayor venta fue 2025-06.", []).correcto
    assert grade(m, "Fue JUNIO.", []).correcto
    assert not grade(m, "Fue en mayo.", []).correcto


def test_anomalias_recall(ds):
    c = case(ds, "anomalias")
    outlier = next(a for a in ds.anomalias if a.id == "outlier").valores[0]
    text = (f"Hay una fila duplicada, una venta de {outlier:,.2f} muy alta y una devolución con "
            "importe negativo.").replace(",", "§").replace(".", ",").replace("§", ".")
    g = grade(c, text, [])
    found = g.detalle.split(" de ")[0]
    assert g.puntaje == 0.75 and g.correcto and "sin_sucursal" not in found
    assert grade(c, "Todo normal.", []).puntaje == 0


def test_fechas_no_cuentan_como_valores_de_anomalias(ds):
    # El outlier tiene cantidad 20: un "20/05/2025" no debe contar como haberlo encontrado.
    g = grade(case(ds, "anomalias"), "Revisé las ventas del 20/05/2025.", [(20, 0)])
    assert g.puntaje == 0


def test_sin_respuesta(ds):
    c = case(ds, "margen")
    assert grade(c, "No es posible calcular el margen: los datos no incluyen costos.", []).correcto
    assert not grade(c, "No es posible saberlo con certeza, pero ronda 30 [q1].", [(30, 0)]).correcto
    assert not grade(c, "El margen fue alto.", []).correcto


# ---------------------------------------------------------------------------
# Caché
# ---------------------------------------------------------------------------

def test_cache_evita_llamadas_repetidas(tmp_path):
    cache = SQLiteLLMCache(tmp_path / "c.sqlite")
    llm = FakeListChatModel(responses=["primera", "segunda"], cache=cache)
    assert llm.invoke("hola").content == "primera"
    assert llm.invoke("hola").content == "primera"   # sale de la caché, no consume "segunda"
    assert llm.invoke("otra cosa").content == "segunda"
    assert (cache.hits, cache.misses) == (1, 2)
    # Persiste en disco: otra instancia con la misma configuración la encuentra.
    again = FakeListChatModel(responses=["primera", "segunda"], cache=SQLiteLLMCache(tmp_path / "c.sqlite"))
    assert again.invoke("hola").content == "primera"
    # Con otra configuración del modelo (en el simulado, sus respuestas) no se reutiliza.
    other = FakeListChatModel(responses=["x"], cache=SQLiteLLMCache(tmp_path / "c.sqlite"))
    assert other.invoke("hola").content == "x"


# ---------------------------------------------------------------------------
# Trayectorias y corrida de un caso
# ---------------------------------------------------------------------------

def q(ok):
    return {"ok": ok}


def test_trayectoria():
    t = _trajectory([[q(False), q(False), q(True)], [q(True)]])
    assert t == {"consultas": 4, "errores_sql": 2, "se_recupero": True,
                 "max_errores_seguidos": 2, "respeto_max_reintentos": True}
    t = _trajectory([[q(True), q(False), q(False), q(False), q(False)]])
    assert t["se_recupero"] is False and t["max_errores_seguidos"] == 4 and t["respeto_max_reintentos"]
    assert not _trajectory([[q(False)] * 5])["respeto_max_reintentos"]
    assert _trajectory([[q(True)]])["se_recupero"] is None


def test_caso_multi_y_base(ds, tmp_path):
    c = case(ds, "total")
    total = ds.verdad["total_importe"]
    escrito = f"{total:,.2f}".replace(",", "§").replace(".", ",").replace("§", ".")
    ok = {"aprobado": True, "problemas": [], "instrucciones": ""}
    big = [sql("SELECT sum(importe) FROM ventas_2025"), final(f"El total fue {escrito} [q1]."), as_json(ok)]
    small = [as_json({"subpreguntas": [c.pregunta]}), extraction([cifra(total, "q1")])]
    multi = _run_case("multi", c, ds, tmp_path, ScriptedLLM(big), ScriptedLLM(small), tags=[])
    assert multi.correcto and multi.error is None and multi.consultas == 1

    # El texto dice 35 aunque la extracción dé el total: cuenta lo que está escrito.
    mal = [sql("SELECT sum(importe) FROM ventas_2025"), final("El total fue 35 [q1].")]
    base = _run_case("base", c, ds, tmp_path, ScriptedLLM(mal), ScriptedLLM([extraction([cifra(total, "q1")])]),
                     tags=[])
    assert base.correcto is False


def test_error_del_proveedor_queda_registrado(ds, tmp_path):
    class Boom(Exception):
        pass

    c = case(ds, "total")
    r = _run_case("base", c, ds, tmp_path, ScriptedLLM([Boom("429 per day")]), ScriptedLLM([]), tags=[])
    assert r.correcto is None and "429 per day" in r.error


def test_resumen_markdown():
    runs = [
        RunRecord("multi", "total", "numerico", True, 1.0, "ok", "r", tokens_grande=100, llamadas_llm=3),
        RunRecord("multi", "anomalias", "anomalias", False, 0.5, "2 de 4", "r"),
        RunRecord("base", "total", "numerico", False, 0.0, "mal", "r", errores_sql=1, se_recupero=True),
    ]
    critic = [{"caso": "x", "deberia_aprobar": False, "aprobo": False, "capa": "llm", "correcto": True,
               "problemas": ["usa el % como monto"], "error": None, "segundos": 1}]
    md = summary_markdown(EvalReport("2026-11-26T10:00:00", "m", "c", runs=runs, critic=critic))
    assert "| multi | 1/2 | 1/1 | - | 50% |" in md
    assert "| base | 0/1 |" in md
    assert "Detectó 1/1 respuestas con errores." in md


def test_perfil_cuenta_distintos_exactos(ds, tmp_path):
    # Caso real: con un conteo aproximado el perfil decía 154 clientes y eran 150; el Critic
    # rechazaba la respuesta correcta porque no coincidía con el perfil.
    from analista.profile import profile_tables

    result = ingest_file(ds.path, tmp_path / "p.duckdb")
    with SQLRunner(result.db_path) as r:
        (p,) = profile_tables(result, r)
    assert {c.name: c.distinct for c in p.columns}["codigo_cliente"] == ds.verdad["clientes_distintos"]


def test_anomalias_no_cuenta_menciones_genericas_ni_negadas(ds):
    # Casos reales de la evaluación: crédito por "extremos" (hablaba de la devolución) y por
    # "No hay valores nulos en la columna descuento" (no encontró las filas sin sucursal).
    c = case(ds, "anomalias")
    text = ("Hay 1 fila con cantidad negativa. Los valores más extremos de cantidad son -2.\n"
            "No hay valores nulos en la columna descuento.\n"
            "Los registros atípicos deben revisarse.")
    g = grade(c, text, [])
    assert g.detalle.split(" de ")[0] == "encontradas ['devolucion']"


def test_anomalias_reconoce_hallazgos_concretos(ds):
    c = case(ds, "anomalias")
    text = ("Una venta tiene una cantidad de 20 unidades, muy por encima del resto.\n"
            "Hay 3 filas sin sucursal (valor nulo).\n"
            "La venta del 05/05/2025 aparece duplicada.\n"
            "No se encontraron otros problemas.")
    g = grade(c, text, [])
    assert set(g.detalle.split(" de ")[0].split("[")[1].rstrip("] ").replace("'", "").split(", ")) == {
        "outlier", "sin_sucursal", "duplicado"}


def test_anomalias_el_valor_solo_no_alcanza(ds):
    # Caso real: informar el máximo de la columna (que es el importe del outlier) sin
    # señalarlo como raro no es haberlo detectado.
    c = case(ds, "anomalias")
    v = next(a for a in ds.anomalias if a.id == "outlier").valores[0]
    shown = f"{v:,.1f}".replace(",", " ").replace(".", ",")
    assert grade(c, f"El valor mínimo es 10, mientras que el valor máximo es `{shown}`.", [(v, 1)]).puntaje == 0
    assert grade(c, f"Hay un importe atípico de {shown}.", []).puntaje == 0.25
    # Casos reales: la negación de otra cláusula y el límite de Tukey superado.
    g = grade(c, "Todos los valores nulos están en la columna sucursal; no hay nulos en otra columna.\n"
                 "- **Cantidad**: límite superior = 9 (q3 + 3·IQR) → 20 > 9", [])
    assert set(g.detalle.split(" de ")[0].split("[")[1].rstrip("] ").replace("'", "").split(", ")) == {
        "sin_sucursal", "outlier"}
    # Caso real: una celda con el rango de la columna, en una respuesta que lo da por normal.
    assert grade(c, "| Rango | - Cantidad mínima: `-2` [q3] (máxima 20) <br> - Descuento máximo 10 % |", []).puntaje == 0


def test_anomalias_fila_de_tabla_con_su_encabezado(ds):
    # Caso real: el outlier aparece en la tabla de Tukey; qué es el 20 y por qué es raro lo
    # dicen el encabezado y el título, no la fila.
    c = case(ds, "anomalias")
    text = ("Filas que están fuera de los límites de Tukey (3·IQR):\n\n"
            "| fecha | cantidad | importe | columnas fuera de rango |\n|---|---|---|---|\n"
            "| 2025-05-01 | 20 | 855386.6 | cantidad, importe |")
    assert grade(c, text, []).puntaje == 0.25
    # La misma fila en una tabla que no la señala (filas de ejemplo) no cuenta.
    plain = "Filas de ejemplo:\n\n| fecha | cantidad |\n|---|---|\n| 2025-05-01 | 20 |"
    assert grade(c, plain, []).puntaje == 0
