"""Gráficos, Visualizer, informe con imágenes y PDF."""

from __future__ import annotations

from pathlib import Path

import pytest

from analista.agents.analyst import Cifra, Respuesta
from analista.agents.pipeline import run_pipeline
from analista.agents.reporter import build_report
from analista.agents.visualizer import choose_charts
from analista.charts import ChartSpec, candidates, column_kind, fmt_compact, fmt_number, render_png
from analista.output import save_report, slugify
from analista.pdf import _absolute_images
from fakes import ScriptedLLM, as_json, cifra, extraction, final, sql


def q(qid, columns, rows, **kw):
    return {"query_id": qid, "ok": True, "columns": columns, "rows": rows, "truncated": False,
            "proposito": "propósito", "sql": "SELECT x, sum(y) FROM t GROUP BY x", **kw}


RUBROS = q("q1", ["rubro", "total"], [["Servicios", 64110.85], ["Limpieza", 17250.0], ["Viáticos", -1500.0]])
MESES = q("q2", ["mes", "total"], [["2026-01-01", 20545.5], ["2026-02-01", 47030.75], ["2026-03-01", 59890.1]])


# ---------------------------------------------------------------------------
# Reglas: qué se puede graficar
# ---------------------------------------------------------------------------

def test_column_kind():
    assert column_kind([1, 2.5, None]) == "numeric"
    assert column_kind(["2026-01-01", "2026-02-01"]) == "temporal"
    assert column_kind(["2026-01", "2026-02"]) == "temporal"
    assert column_kind(["A", "B"]) == "text"
    assert column_kind([True, False]) == "text"  # los booleanos no son una magnitud
    assert column_kind([None]) == "empty"


def test_candidatos_segun_la_forma_del_resultado():
    assert [(c.tipo, c.x, c.y) for c in candidates(RUBROS)] == [("barras", "rubro", "total")]
    assert [(c.tipo, c.x, c.y) for c in candidates(MESES)] == [("linea", "mes", "total")]


@pytest.mark.parametrize("query", [
    q("q1", ["total"], [[60]]),                                    # una sola columna
    q("q1", ["rubro", "total"], [["A", 1]]),                       # una sola fila
    q("q1", ["rubro", "total"], [["A", 1], ["A", 2]]),             # categorías repetidas: filas sueltas
    q("q1", ["rubro", "total"], [["A", 1], ["B", 2]], truncated=True),  # resultado incompleto
    q("q1", ["rubro", "total"], [["A", 1], ["B", 2]], ok=False),
    # Listado de filas sueltas (caso real: fechas distintas por casualidad, sin agregar).
    q("q1", ["fecha", "cantidad"], [["2025-01-31", 1], ["2025-02-10", 1], ["2025-09-17", 1]],
      sql="SELECT * FROM ventas WHERE sucursal IS NULL"),
    q("q1", ["rubro", "total"], [["A", 1], ["B", 2]], graficable=False),  # revisión estándar
])
def test_sin_candidatos(query):
    assert candidates(query) == []


def test_formato_argentino():
    assert fmt_number(127466.35) == "127.466,35"
    assert fmt_number(27600.0) == "27.600"
    assert fmt_number(15755.5, 2) == "15.755,50"
    assert fmt_number(-1500) == "-1.500"
    assert fmt_compact(20000) == "20 mil"
    assert fmt_compact(1_250_000) == "1,25 M"  # antes "1,2 M": redondeaba mal
    # Con la separación de las marcas: los decimales justos para que ninguna se repita.
    assert [fmt_compact(v, 250_000) for v in (2_000_000, 2_250_000)] == ["2,00 M", "2,25 M"]
    assert [fmt_compact(v, 500_000) for v in (2_000_000, 2_500_000)] == ["2,0 M", "2,5 M"]
    assert fmt_compact(3_000_000, 1_000_000) == "3 M"
    assert fmt_compact(500) == "500"


@pytest.mark.parametrize("query,spec", [
    (RUBROS, ChartSpec(tipo="barras", query_id="q1", x="rubro", y="total", titulo="Gasto por rubro")),
    (MESES, ChartSpec(tipo="linea", query_id="q2", x="mes", y="total", titulo="Gasto por mes")),
])
def test_render_png(tmp_path, query, spec):
    path = render_png(spec, query, tmp_path / "g.png")
    assert path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


# ---------------------------------------------------------------------------
# Visualizer
# ---------------------------------------------------------------------------

def result(question, queries, cited):
    answer = Respuesta(respuesta="r", cifras=[Cifra(valor=1, query_id=c, descripcion="d") for c in cited])
    return {"question": question, "answer": answer, "queries": queries}


def test_visualizer_sin_opciones_no_llama_al_modelo():
    llm = ScriptedLLM([])
    res = choose_charts("¿Total?", [result("¿Total?", [q("q1", ["t"], [[60]])], ["q1"])], llm)
    assert res.charts == [] and llm.calls == []


def test_visualizer_solo_ofrece_consultas_citadas():
    # q2 tiene forma graficable pero la respuesta no la cita: no respalda la respuesta.
    llm = ScriptedLLM([as_json({"graficos": [{"opcion": 1, "titulo": "Gasto por rubro"}]})])
    res = choose_charts("x", [result("x", [RUBROS, MESES], ["q1"])], llm)
    assert [c.query_id for c in res.charts] == ["q1"]
    assert "2." not in llm.calls[0]["messages"][1].content  # una sola opción ofrecida


def test_visualizer_usa_las_citas_del_texto_si_la_extraccion_fallo():
    """Caso real: la extracción de cifras falló y la respuesta de ventas por sucursal quedó
    sin gráfico, aunque el texto citaba la consulta."""
    llm = ScriptedLLM([as_json({"graficos": [{"opcion": 1, "titulo": "Gasto por rubro"}]})])
    answer = Respuesta(respuesta="r", cifras=[], texto_citado="Servicios: 64.110,85 [q1].")
    res = choose_charts("x", [{"question": "x", "answer": answer, "queries": [RUBROS]}], llm)
    assert [c.query_id for c in res.charts] == ["q1"]


def test_visualizer_elige_y_titula():
    llm = ScriptedLLM([as_json({"graficos": [{"opcion": 2, "titulo": "Gasto mensual"}]})])
    res = choose_charts("x", [result("a", [RUBROS], ["q1"]), result("b", [MESES], ["q2"])], llm)
    assert [(c.query_id, c.titulo, c.seccion) for c in res.charts] == [("q2", "Gasto mensual", 1)]
    assert not res.fallback


def test_visualizer_puede_no_elegir_ninguno():
    llm = ScriptedLLM([as_json({"graficos": []})])
    assert choose_charts("x", [result("a", [RUBROS], ["q1"])], llm).charts == []


def test_visualizer_opcion_invalida_usa_respaldo():
    llm = ScriptedLLM([as_json({"graficos": [{"opcion": 7, "titulo": "t"}]}),
                       as_json({"graficos": [{"opcion": 9, "titulo": "t"}]})])
    res = choose_charts("x", [result("a", [RUBROS], ["q1"]), result("b", [MESES], ["q2"])], llm)
    assert res.fallback and "opciones inexistentes" in res.error
    assert [(c.query_id, c.seccion) for c in res.charts] == [("q1", 0), ("q2", 1)]


# ---------------------------------------------------------------------------
# Informe con imágenes, PDF y guardado
# ---------------------------------------------------------------------------

def test_reporter_inserta_cada_grafico_bajo_su_respuesta():
    charts = [ChartSpec(tipo="linea", query_id="q2", x="mes", y="total", titulo="Por mes", seccion=1)]
    results = [result("¿A?", [RUBROS], ["q1"]), result("¿B?", [MESES], ["q2"])]
    for r in results:
        r["critic"] = None
    rep = build_report("Pregunta", results, [], charts=charts)
    md = rep.markdown
    assert rep.charts[0].archivo == "grafico_1.png"
    assert md.index("## ¿B?") < md.index("![Por mes](grafico_1.png)")
    assert md.index("## ¿A?") < md.index("## ¿B?")


def test_pdf_solo_incrusta_graficos_propios(tmp_path):
    (tmp_path / "grafico_1.png").write_bytes(b"x")
    html = ('<p><img alt="ok" src="grafico_1.png" /></p>'
            '<img src="C:/Windows/secreto.png"><IMG SRC="../grafico_1.png"><img src="grafico_2.png">')
    out = _absolute_images(html, tmp_path)
    assert out.count("<img") == 1 and (tmp_path / "grafico_1.png").resolve().as_posix() in out


def test_slugify():
    assert slugify("¿Qué rubro gastó más en 2026?") == "que-rubro-gasto-mas-en-2026"
    assert slugify("¿?") == "informe"


@pytest.fixture
def gastos(write_csv, load):
    csv = write_csv(
        "Fecha;Rubro;Importe\n05/01/2026;Luz;100\n10/02/2026;Gas;250,5\n15/03/2026;Luz;80\n",
        name="gastos.csv",
    )
    return load(csv)


def test_flujo_completo_guarda_md_png_y_pdf(gastos, tmp_path):
    ingest, runner = gastos
    ok = {"aprobado": True, "problemas": [], "instrucciones": ""}
    big = [sql("SELECT rubro, sum(importe) AS total FROM gastos GROUP BY 1 ORDER BY 2 DESC"),
           final("Gas suma 250,5 [q1] y Luz 180 [q1]."), as_json(ok)]
    small = [as_json({"subpreguntas": ["¿Gasto por rubro?"]}),
             extraction([cifra(250.5, "q1"), cifra(180, "q1")]),
             as_json({"graficos": [{"opcion": 1, "titulo": "Gasto por rubro"}]})]
    res = run_pipeline("¿Gasto por rubro?", ingest, runner, ScriptedLLM(big), ScriptedLLM(small))
    assert [c.archivo for c in res.charts] == ["grafico_1.png"]
    assert "![Gasto por rubro](grafico_1.png)" in res.report_markdown

    saved = save_report(res, tmp_path / "salida")
    assert saved.errors == []
    assert (tmp_path / "salida" / "grafico_1.png").is_file()
    assert saved.markdown.read_text(encoding="utf-8") == res.report_markdown
    assert saved.pdf.read_bytes()[:5] == b"%PDF-"


def test_grafico_que_falla_no_impide_guardar(gastos, tmp_path, monkeypatch):
    import analista.output as out

    ingest, runner = gastos
    ok = {"aprobado": True, "problemas": [], "instrucciones": ""}
    big = [sql("SELECT rubro, sum(importe) AS total FROM gastos GROUP BY 1"), final("Gas 250,5 [q1]."), as_json(ok)]
    small = [as_json({"subpreguntas": ["x"]}), extraction([cifra(250.5, "q1")]),
             as_json({"graficos": [{"opcion": 1, "titulo": "T"}]})]
    res = run_pipeline("x", ingest, runner, ScriptedLLM(big), ScriptedLLM(small))

    def boom(*a, **k):
        raise RuntimeError("falló matplotlib")

    monkeypatch.setattr(out, "render_png", boom)
    saved = save_report(res, tmp_path / "s")
    assert "falló matplotlib" in saved.errors[0]
    assert "No se pudo generar el gráfico «T»" in saved.markdown.read_text(encoding="utf-8")
    assert saved.pdf is not None


def test_pdf_con_codigo_en_negrita_y_cursiva(tmp_path):
    # Caso real: "**`q7`**" en un informe hacía fallar el PDF entero (faltaba la mono en negrita).
    from analista.pdf import markdown_to_pdf
    out = tmp_path / "informe.pdf"
    markdown_to_pdf("# T\n\nVer **`q7`**, *`q8`* y ***`q9`***.\n", tmp_path, out)
    assert out.stat().st_size > 1000


def test_mas_de_20_categorias_grafica_las_primeras(tmp_path):
    """Caso real: 50 barrios y 24 provincias quedaban sin gráfico."""
    from analista.charts import _shown_rows

    rows = [[f"barrio {i}", 100 - i] for i in range(50)]
    ordered = q("q1", ["barrio", "precio"], rows, sql="SELECT barrio, avg(p) FROM t GROUP BY 1 ORDER BY 2 DESC")
    (spec,) = candidates(ordered)
    assert spec.tipo == "barras" and spec.primeras == 20 and "(primeros 20)" in spec.titulo
    assert "las primeras 20 de 50 filas" in spec.describe(ordered)
    assert [r[0] for r in _shown_rows(spec, ordered, 1)] == [f"barrio {i}" for i in range(20)]
    # Sin ORDER BY, las de mayor valor.
    unordered = q("q1", ["barrio", "precio"], list(reversed(rows)))
    assert [r[1] for r in _shown_rows(candidates(unordered)[0], unordered, 1)][:2] == [100, 99]
    assert render_png(spec, ordered, tmp_path / "b.png").exists()


def test_columna_de_anios_es_un_eje_de_tiempo(tmp_path):
    """Caso real: patentamientos por año (anio entero) quedaba sin gráfico."""
    query = q("q1", ["anio", "total"], [[2000 + i, 1000 + i * 10] for i in range(27)])
    (spec,) = candidates(query)
    assert (spec.tipo, spec.x, spec.y, spec.primeras) == ("linea", "anio", "total", 0)
    assert render_png(spec, query, tmp_path / "a.png").exists()
    # Un entero cualquiera no es un año, y un año fuera de rango tampoco.
    assert candidates(q("q1", ["cantidad", "total"], [[2000 + i, i] for i in range(5)])) == []
    assert candidates(q("q1", ["anio", "total"], [[i, i] for i in range(5)])) == []
