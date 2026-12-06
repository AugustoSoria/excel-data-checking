"""Reporter: arma el informe final en Markdown.

El informe lo arma código, no un LLM: las respuestas ya verificadas se copian tal cual, así
ningún número cambia en el último paso. El LLM interviene solo cuando hubo varias
subpreguntas, para escribir una conclusión que responda la pregunta original; esa conclusión
cita las consultas [qN] y pasa por la misma verificación determinista que el Critic. Si no la
pasa, el informe sale sin conclusión (y lo aclara).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from ..charts import ChartSpec
from ..llm import is_request_too_large
from ..sql_tool import fmt_value
from .analyst import Respuesta, structure_answer
from .common import normalize_citations, sum_tokens, text_of, uncited_numbers
from .critic import verify_figures

CONCLUSION_PROMPT = """\
Escribís la conclusión de un informe de datos. Recibís la pregunta del usuario y las \
respuestas ya verificadas a cada subpregunta, con sus cifras y la consulta de origen (qN).

- Respondé la pregunta original en 2 a 5 oraciones, en su idioma.
- Usá solo las cifras provistas. Después de cada número poné el id de su consulta entre \
corchetes, por ejemplo "64.110,85 [q2]". No calcules números nuevos.
- No repitas todo el detalle: sintetizá lo importante.
- Texto normal, sin JSON ni títulos."""

RESULT_ROWS = 5  # filas del resultado que se muestran en "Cómo se calculó"


@dataclass
class ReportResult:
    markdown: str
    conclusion: Respuesta | None = None  # conclusión verificada (texto y cifras)
    conclusion_error: str | None = None
    tokens: dict[str, int] = field(default_factory=dict)        # modelo principal
    small_tokens: dict[str, int] = field(default_factory=dict)  # modelo chico
    charts: list[ChartSpec] = field(default_factory=list)       # con su nombre de archivo


def build_report(
    question: str,
    results: list[dict],
    data_warnings: list[str],
    llm: BaseChatModel | None = None,
    llm_small: BaseChatModel | None = None,
    charts: list[ChartSpec] | None = None,
    notes=None,
) -> ReportResult:
    """`results`: una entrada por subpregunta (ver pipeline.py). `charts`: gráficos elegidos
    por el Visualizer; se les asigna nombre de archivo (grafico_N.png) y se insertan debajo de
    la respuesta que respaldan. Los PNG los dibuja quien guarda el informe (output.py)."""
    charts = [c.model_copy(update={"archivo": f"grafico_{i}.png"}) for i, c in enumerate(charts or [], start=1)]
    report = ReportResult(markdown="", charts=charts)
    answered = [r for r in results if r["answer"]]

    conclusion_md = None
    if len(results) > 1 and answered and llm is not None:
        conclusion_md = _conclusion(question, answered, llm, llm_small or llm, report)

    md = [f"# {question}", ""]
    if len(results) == 1:
        md += [_answer_text(results[0]), "", *_images(charts, 0)]
    else:
        if conclusion_md:
            md += [conclusion_md, ""]
        for i, r in enumerate(results):
            md += [f"## {r['question']}", "", _answer_text(r), "", *_images(charts, i)]

    # `notes`: advertencias del flujo (p. ej. que respondió un modelo de respaldo). Es una
    # función porque la conclusión de arriba también puede haber usado el respaldo.
    warnings = _warnings(results, report) + (notes() if notes else [])
    if warnings:
        md += ["## Advertencias", "", *[f"- {w}" for w in warnings], ""]
    if data_warnings:
        md += ["## Sobre los datos", "", *[f"- {w}" for w in data_warnings], ""]

    used = _cited_queries(results, report)
    if used:
        md += ["## Cómo se calculó", ""]
        for q in used:
            md += _query_block(q)
    report.markdown = "\n".join(md).rstrip() + "\n"
    return report


def _query_block(q: dict) -> list[str]:
    """Una consulta citada, para quien no sabe SQL: qué averigua, cómo lo calcula en palabras,
    qué devolvió (las primeras filas) y, al final, el SQL."""
    out = [f"**{q['query_id']}**: {q.get('proposito', '')}", ""]
    if q.get("explicacion"):
        out += [q["explicacion"].strip(), ""]
    out += [*_result_table(q), "```sql", q["sql"], "```", ""]
    return out


def _result_table(q: dict) -> list[str]:
    rows, cols = q.get("rows") or [], q.get("columns") or []
    if not cols:
        return []
    if not rows:
        return ["Resultado: ninguna fila.", ""]
    total = f"más de {len(rows)}" if q.get("truncated") else str(len(rows))
    label = "Resultado:" if len(rows) <= RESULT_ROWS and not q.get("truncated") else (
        f"Resultado (primeras {RESULT_ROWS} filas de {total}):")
    def cell(v: object) -> str:
        return _human(v).replace("|", "\\|").replace("\n", " ")

    lines = ["| " + " | ".join(cell(c) for c in cols) + " |", "|" + " --- |" * len(cols)]
    lines += ["| " + " | ".join(cell(v) for v in r) + " |" for r in rows[:RESULT_ROWS]]
    return [label, "", *lines, ""]


def _human(v: object) -> str:
    """Un valor del resultado para una persona, en formato argentino: 41.200.000,5 y 05/01/2026.
    Hasta 9.999 sin separador de miles, así un año (2025) o un código no parecen montos."""
    if v is None:
        return "(vacío)"
    if isinstance(v, bool):
        return "sí" if v else "no"
    if isinstance(v, datetime):
        return v.strftime("%d/%m/%Y %H:%M") if (v.hour, v.minute, v.second) != (0, 0, 0) else v.strftime("%d/%m/%Y")
    if isinstance(v, date):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, (int, float, Decimal)):
        n = float(v)
        if isinstance(v, int) or n.is_integer():
            s = f"{int(n):,}" if abs(n) >= 10_000 else str(int(n))
        elif abs(n) < 0.01:
            s = fmt_value(n)  # muy chico: sin redondear a 0
        else:
            s = f"{n:,.2f}" if abs(n) >= 10_000 else f"{n:.2f}"  # 2 decimales fijos, como un importe
        return s.replace(",", "\0").replace(".", ",").replace("\0", ".")
    return fmt_value(v)


def _images(charts: list[ChartSpec], section: int) -> list[str]:
    out = []
    for c in charts:
        if c.seccion == section:
            out += [f"![{c.titulo}]({c.archivo})", ""]
    return out


def _answer_text(r: dict) -> str:
    if r["answer"]:
        return r["answer"].respuesta
    return f"No se pudo responder: {r.get('error') or 'error desconocido'}"


def _warnings(results: list[dict], report: ReportResult) -> list[str]:
    out: list[str] = []
    for r in results:
        if r["answer"]:
            out += r["answer"].advertencias
        if r.get("uncited"):
            prefix = f"En «{r['question']}», e" if len(results) > 1 else "E"
            out.append(f"{prefix}stos números no se pudieron verificar contra una consulta: {', '.join(r['uncited'])}.")
        critic = r.get("critic")
        if critic and not critic.approved:
            prefix = f"En «{r['question']}», " if len(results) > 1 else ""
            out += [f"{prefix}el revisor señaló un posible problema que no se pudo corregir: {p}"
                    for p in critic.problems]
        elif critic and critic.layer == "sin_revisar":
            out.append(f"La respuesta a «{r['question']}» no pudo ser revisada.")
    if report.conclusion_error == TOO_LARGE:
        out.append("No se incluyó una conclusión general: las respuestas eran demasiado largas para resumirlas.")
    elif report.conclusion_error:
        out.append("No se incluyó una conclusión general porque no se pudieron verificar sus cifras.")
    return list(dict.fromkeys(w.strip() for w in out if w.strip()))  # sin duplicados, en orden


def _cited_queries(results: list[dict], report: ReportResult) -> list[dict]:
    ids: list[str] = []
    for r in results:
        if r["answer"]:
            ids += [c.query_id for c in r["answer"].cifras]
    if report.conclusion is not None:
        ids += [c.query_id for c in report.conclusion.cifras]
    by_id = {q["query_id"]: q for r in results for q in r["queries"] if q["ok"]}
    return [by_id[i] for i in dict.fromkeys(ids) if i in by_id]


MAX_CONCLUSION_ANSWER_CHARS = 1200  # por subpregunta
TOO_LARGE = "el pedido para la conclusión superó el máximo del proveedor"
MAX_CONCLUSION_FIGURES = 12          # por subpregunta


def _conclusion(question, answered, llm, llm_small, report: ReportResult) -> str | None:
    # Cada respuesta recortada y sus cifras principales, sin las celdas de las tablas: para
    # sintetizar alcanza. Caso real (locales en venta, "¿hay algo raro?"): las 4 respuestas
    # completas, con sus tablas de filas y cada celda como cifra, superaron los 8.000 tokens por
    # pedido de Groq en el plan gratuito y la corrida falló en el último paso.
    parts = []
    for r in answered:
        main = [c for c in r["answer"].cifras if not c.descripcion.startswith("celda de tabla")]
        cifras = "\n".join(f"  - {c.descripcion}: {c.valor} [{c.query_id}]" for c in main[:MAX_CONCLUSION_FIGURES])
        text = r["answer"].respuesta
        if len(text) > MAX_CONCLUSION_ANSWER_CHARS:
            text = text[:MAX_CONCLUSION_ANSWER_CHARS].rstrip() + " (…)"
        parts.append(f"Subpregunta: {r['question']}\nRespuesta: {text}\nCifras:\n{cifras or '  (ninguna)'}")
    prompt = [SystemMessage(CONCLUSION_PROMPT),
              HumanMessage(f"Pregunta del usuario: {question}\n\n" + "\n\n".join(parts))]
    try:
        reply = llm.invoke(prompt)
    except Exception as e:  # noqa: BLE001 - solo el pedido demasiado grande se tolera
        if not is_request_too_large(e):
            raise
        # La conclusión es opcional: sin ella, el informe sigue (con las respuestas verificadas).
        report.conclusion_error = TOO_LARGE
        return None
    report.tokens = sum_tokens([reply])
    text = normalize_citations(text_of(reply).strip())
    if not text:
        report.conclusion_error = "conclusión vacía"
        return None
    pending = uncited_numbers(text, exempt=question)
    if pending:
        report.conclusion_error = f"la conclusión tiene números sin cita: {', '.join(pending)}"
        return None

    queries = [q for r in answered for q in r["queries"]]
    llm_json = llm_small.bind(response_format={"type": "json_object"})
    parsed, error, small_tokens = structure_answer(text, queries, llm_json)
    report.small_tokens = small_tokens
    problems = verify_figures(parsed.cifras, queries) if error is None else [error]
    if problems:
        report.conclusion_error = "; ".join(problems)
        return None
    report.conclusion = parsed
    return parsed.respuesta

