"""Grafo completo: Planner → Analyst ⇄ Critic → Reporter.

    START → planificar → analizar → verificar ─┬─→ analizar   (el Critic rechazó: reintento con su devolución)
                            ▲                  ├─→ analizar   (siguiente subpregunta)
                            └──────────────────┘
                                               └─→ visualizar → reportar → END

- Las subpreguntas se procesan en secuencia, no en paralelo: con el límite de tokens por
  minuto de Groq, varias en paralelo chocarían contra la cuota. Además, en secuencia cada
  subpregunta puede usar las respuestas de las anteriores como contexto.
- MAX_REVISIONS acota cuántas veces el Critic puede devolver una subpregunta. Si después de
  eso sigue rechazada, la respuesta se conserva y el problema va a las advertencias del
  informe: es mejor una respuesta con una advertencia explícita que ninguna.
- El SQLRunner se comparte entre todas las subpreguntas: los ids de consulta (q1, q2...) son
  únicos en todo el informe.
"""

from __future__ import annotations

import operator
from dataclasses import dataclass, field
from typing import Annotated, Any, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import RunnableLambda
from langgraph.graph import END, START, StateGraph

from ..charts import ChartSpec
from ..ingest import IngestResult, TableInfo
from ..profile import profile_tables, render_profiles
from ..sql_tool import SQLRunner
from .analyst import run_analyst
from .common import add_tokens
from .critic import CriticResult, review
from .planner import make_plan
from .reporter import build_report
from .visualizer import choose_charts

MAX_REVISIONS = 1


class PipelineState(TypedDict, total=False):
    question: str
    profile_text: str
    data_warnings: list[str]
    plan: list[str]
    plan_fallback: bool
    preloaded: list[list[dict]]  # consultas ya armadas por subpregunta (revisión estándar)
    index: int                 # subpregunta en curso
    revision: int              # 0 = primer intento de la subpregunta en curso
    feedback: str | None       # devolución del Critic para el próximo intento
    current: dict | None       # último resultado del Analyst para la subpregunta en curso
    results: Annotated[list[dict], operator.add]
    attempts: Annotated[list[dict], operator.add]  # todos los intentos (trayectoria completa)
    usage: Annotated[list[dict], operator.add]     # tokens por agente y modelo
    charts: list[ChartSpec]
    charts_fallback: bool
    report: str


@dataclass
class PipelineResult:
    question: str
    plan: list[str]
    plan_fallback: bool
    results: list[dict]
    attempts: list[dict]
    report_markdown: str
    charts: list[ChartSpec] = field(default_factory=list)  # con nombre de archivo, en orden
    charts_fallback: bool = False
    usage: list[dict] = field(default_factory=list)

    def query(self, query_id: str) -> dict | None:
        return next((q for a in self.attempts for q in a["queries"] if q["query_id"] == query_id), None)

    def tokens_by_model(self) -> dict[str, dict[str, int]]:
        out: dict[str, dict[str, int]] = {}
        for u in self.usage:
            out[u["modelo"]] = add_tokens(out.get(u["modelo"], {}), u)
        return out


def _run_preloaded(runner: SQLRunner, specs: list[dict]) -> list[dict]:
    """Ejecuta las consultas ya armadas de la revisión estándar."""
    out = []
    for spec in specs:
        res = runner.run(spec["sql"])
        out.append({
            "query_id": res.query_id, "proposito": spec["proposito"], "sql": res.sql, "ok": res.ok,
            "error": res.error, "columns": res.columns, "rows": res.rows, "truncated": res.truncated,
            "elapsed_s": round(res.elapsed_s, 4),
            # Armada por el sistema (correcta por construcción; el Critic no la revisa con LLM).
            "preparada": True,
            # Son listados de filas y estadísticos de columnas distintas: no se grafican.
            "graficable": False,
        })
    return out


def build_pipeline(
    llm: BaseChatModel, llm_small: BaseChatModel, runner: SQLRunner, tables: list[TableInfo] | None = None,
):
    # Un paso propio en las trazas, como cada SQL del Analyst.
    revision_estandar = RunnableLambda(lambda specs: _run_preloaded(runner, specs), name="revision_estandar")

    def planificar(state: PipelineState) -> dict:
        plan = make_plan(state["question"], state["profile_text"], llm_small, tables)
        return {
            "plan": plan.subquestions, "plan_fallback": plan.fallback, "preloaded": plan.preloaded,
            "index": 0, "revision": 0,
            "feedback": None, "usage": [_usage("planner", "chico", plan.tokens)],
        }

    def analizar(state: PipelineState) -> dict:
        subq = state["plan"][state["index"]]
        specs = (state.get("preloaded") or [])[state["index"]:state["index"] + 1]
        res = run_analyst(
            subq, state["profile_text"], llm, runner, llm_small,
            context=_context(state, subq),
            preloaded=revision_estandar.invoke(specs[0]) if specs else None,
        )
        current = {
            "question": subq, "status": res.status, "answer": res.answer, "error": res.error,
            "queries": res.queries, "llm_calls": res.llm_calls, "format_failures": res.format_failures,
            "structure_error": res.structure_error, "uncited": res.uncited,
            "revision": state.get("revision", 0),
        }
        return {
            "current": current,
            "usage": [_usage("analyst", "grande", res.tokens), _usage("analyst", "chico", res.small_tokens)],
        }

    def verificar(state: PipelineState) -> dict:
        current = dict(state["current"])
        revision = state.get("revision", 0)
        update: dict[str, Any] = {}

        if current["status"] == "ok":
            critic = review(
                current["question"], state["question"], state["profile_text"],
                current["answer"], current["queries"], llm,
            )
            update["usage"] = [_usage("critic", "grande", critic.tokens)]
        else:
            critic = None  # no hay respuesta que revisar: el error va directo al informe
        current["critic"] = critic
        update["attempts"] = [current]

        if critic is not None and not critic.approved and revision < MAX_REVISIONS:
            # Otro intento con la devolución del Critic.
            update |= {"revision": revision + 1, "feedback": _revision_note(current, critic)}
        else:
            update |= {
                "results": [current], "index": state["index"] + 1, "revision": 0, "feedback": None,
            }
        return update

    def despues_de_verificar(state: PipelineState) -> str:
        if state.get("feedback") or state["index"] < len(state["plan"]):
            return "analizar"
        return "visualizar"

    def visualizar(state: PipelineState) -> dict:
        vis = choose_charts(state["question"], state["results"], llm_small)
        return {"charts": vis.charts, "charts_fallback": vis.fallback,
                "usage": [_usage("visualizer", "chico", vis.tokens)]}

    def reportar(state: PipelineState) -> dict:
        rep = build_report(state["question"], state["results"], state["data_warnings"], llm, llm_small,
                           charts=state.get("charts", []))
        return {
            "report": rep.markdown,
            "charts": rep.charts,
            "usage": [_usage("reporter", "grande", rep.tokens), _usage("reporter", "chico", rep.small_tokens)],
        }

    g = StateGraph(PipelineState)
    g.add_node("planificar", planificar)
    g.add_node("analizar", analizar)
    g.add_node("verificar", verificar)
    g.add_node("visualizar", visualizar)
    g.add_node("reportar", reportar)
    g.add_edge(START, "planificar")
    g.add_edge("planificar", "analizar")
    g.add_edge("analizar", "verificar")
    g.add_conditional_edges("verificar", despues_de_verificar, ["analizar", "visualizar"])
    g.add_edge("visualizar", "reportar")
    g.add_edge("reportar", END)
    return g.compile(name="analista")


def run_pipeline(
    question: str,
    ingest: IngestResult,
    runner: SQLRunner,
    llm: BaseChatModel,
    llm_small: BaseChatModel,
    config: dict | None = None,
) -> PipelineResult:
    profiles = profile_tables(ingest, runner)
    graph = build_pipeline(llm, llm_small, runner, ingest.tables)
    state = graph.invoke(
        {
            "question": question,
            "profile_text": render_profiles(profiles),
            "data_warnings": [w for p in profiles for w in p.warnings],
            "results": [], "attempts": [], "usage": [],
        },
        {**(config or {}), "recursion_limit": 100},
    )
    return PipelineResult(
        question=question,
        plan=state["plan"],
        plan_fallback=state.get("plan_fallback", False),
        results=state["results"],
        attempts=state["attempts"],
        report_markdown=state["report"],
        charts=state.get("charts", []),
        charts_fallback=state.get("charts_fallback", False),
        usage=[u for u in state["usage"] if u["input"] or u["output"]],
    )


# ---------------------------------------------------------------------------
# Auxiliares
# ---------------------------------------------------------------------------

def _usage(agent: str, model: str, tokens: dict[str, int]) -> dict:
    return {"agente": agent, "modelo": model, "input": tokens.get("input", 0), "output": tokens.get("output", 0)}


def _context(state: PipelineState, subq: str) -> str | None:
    """Lo que el Analyst necesita saber además de su subpregunta."""
    parts = []
    if subq.strip() != state["question"].strip():
        parts.append(f"Esta pregunta es parte de una más amplia del usuario: {state['question']}")
    previous = [r for r in state.get("results", []) if r["answer"]]
    if previous:
        parts.append("Respuestas ya obtenidas (podés usarlas como contexto, pero citá solo tus consultas):")
        parts += [f"- {r['question']}: {r['answer'].respuesta}" for r in previous]
    if state.get("feedback"):
        parts.append(state["feedback"])
    if not parts:
        return None
    return "Contexto (no es parte de los datos):\n" + "\n".join(parts)


def _revision_note(current: dict, critic: CriticResult) -> str:
    sqls = "\n".join(f"  {q['query_id']}: {q['sql']}" for q in current["queries"] if q["ok"])
    return (
        "Un revisor rechazó tu intento anterior para esta pregunta. Rehacé el análisis "
        "corrigiendo lo que señala.\n"
        f"Tu respuesta anterior: {current['answer'].respuesta}\n"
        f"Consultas que habías hecho:\n{sqls or '  (ninguna)'}\n"
        f"{critic.feedback()}"
    )
