"""Grafo completo: Planner → Analyst ⇄ Critic → Reporter.

    START → planificar → aprobar_plan → analizar → verificar ─┬─→ analizar   (el Critic rechazó: reintento)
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

Recuperación ante fallas (etapa 8):
- Con un checkpointer (ver checkpoints.py), el estado se guarda después de cada nodo. Si una
  corrida se corta (cupo agotado, red, proceso caído), `resume_pipeline` la retoma desde el
  último nodo completo: lo ya analizado y verificado no se vuelve a pagar.
- `aprobar_plan`: con `approve_plan=True`, el flujo se pausa (interrupt) después del Planner
  para que una persona apruebe o edite el plan antes de gastar tokens en el análisis.
- Los modelos de respaldo están en llm.py. Si se usó alguno, el informe lo dice.
"""

from __future__ import annotations

import operator
import re
import uuid
from dataclasses import dataclass, field
from typing import Annotated, Any, TypedDict

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import RunnableLambda
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from ..charts import ChartSpec
from ..ingest import IngestResult, TableInfo
from ..profile import profile_tables, render_profiles
from ..llm import model_name
from ..sql_tool import SQLRunner
from .analyst import run_analyst
from .common import TABLE_MARK, add_tokens
from .critic import CriticResult, review
from .planner import MAX_SUBQUESTIONS, make_plan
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
    approve_plan: bool         # pausar después del Planner para que una persona apruebe el plan
    plan_edited: bool          # la persona cambió el plan
    models: Annotated[list[str], operator.add]  # modelos que respondieron (para detectar respaldos)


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
    thread_id: str | None = None
    fallback_models: list[str] = field(default_factory=list)  # respaldos que se usaron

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
            "query_id": res.query_id, "proposito": spec["proposito"],
            "explicacion": spec.get("explicacion", ""), "sql": res.sql, "ok": res.ok,
            "error": res.error, "columns": res.columns, "rows": res.rows, "truncated": res.truncated,
            "elapsed_s": round(res.elapsed_s, 4),
            # Armada por el sistema (correcta por construcción): el Critic no la revisa con el
            # modelo principal, solo compara con el chico lo que la respuesta dice de ella.
            "preparada": True,
            # Columnas que repiten un total en cada fila (la primera, cuántas filas hay en total).
            "totales": spec.get("totales", []),
            # Otras columnas que calcula la consulta, y textos que llevan conteos adentro.
            "calculadas": spec.get("calculadas", []),
            "conteos_en_texto": spec.get("conteos_en_texto", []),
            # Son listados de filas y estadísticos de columnas distintas: no se grafican.
            "graficable": False,
        })
    return out


def build_pipeline(
    llm: BaseChatModel,
    llm_small: BaseChatModel,
    runner: SQLRunner,
    tables: list[TableInfo] | None = None,
    checkpointer: Any = None,
    tracker: "ModelTracker | None" = None,
):
    # Un paso propio en las trazas, como cada SQL del Analyst.
    revision_estandar = RunnableLambda(lambda specs: _run_preloaded(runner, specs), name="revision_estandar")
    tracker = tracker or ModelTracker()
    expected = {m for m in (model_name(llm), model_name(llm_small)) if m}

    def tracked(node):
        """Guarda en el estado qué modelos respondieron en el nodo: así se sabe si hubo un
        respaldo aunque el flujo se haya reanudado en otro proceso."""
        def wrapper(state: PipelineState) -> dict:
            update = node(state)
            return {**update, "models": tracker.drain()}
        wrapper.__name__ = node.__name__
        return wrapper

    def fallback_notes(state: PipelineState) -> list[str]:
        used = set(state.get("models", [])) | set(tracker.peek())
        backups = sorted(used - expected) if expected else []
        if not backups:
            return []
        return [f"Parte del análisis la hizo el modelo de respaldo {', '.join(backups)}, porque el "
                "modelo principal no estuvo disponible (cupo diario agotado o falla del servicio)."]

    def planificar(state: PipelineState) -> dict:
        plan = make_plan(state["question"], state["profile_text"], llm_small, tables)
        return {
            "plan": plan.subquestions, "plan_fallback": plan.fallback, "preloaded": plan.preloaded,
            "index": 0, "revision": 0,
            "feedback": None, "usage": [_usage("planner", "chico", plan.tokens)],
        }

    def aprobar_plan(state: PipelineState) -> dict:
        if not state.get("approve_plan"):
            return {}
        # Pausa el flujo. Al reanudar, `interrupt` devuelve lo que mandó la persona: True
        # (aprobado tal cual) o el plan editado (ya validado por `resume_pipeline`).
        decision = interrupt({"question": state["question"], "plan": state["plan"]})
        if decision is True or decision == state["plan"]:
            return {}
        # Las consultas preparadas corresponden al plan original: con otro plan, las escribe
        # el Analyst.
        return {"plan": list(decision), "preloaded": [], "plan_edited": True}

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
                current["answer"], current["queries"], llm, llm_small,
            )
            update["usage"] = [_usage("critic", critic.model, critic.tokens)]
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
                           charts=state.get("charts", []), notes=lambda: fallback_notes(state))
        return {
            "report": rep.markdown,
            "charts": rep.charts,
            "usage": [_usage("reporter", "grande", rep.tokens), _usage("reporter", "chico", rep.small_tokens)],
        }

    g = StateGraph(PipelineState)
    for node in (planificar, aprobar_plan, analizar, verificar, visualizar, reportar):
        g.add_node(node.__name__, tracked(node))
    g.add_edge(START, "planificar")
    g.add_edge("planificar", "aprobar_plan")
    g.add_edge("aprobar_plan", "analizar")
    g.add_edge("analizar", "verificar")
    g.add_conditional_edges("verificar", despues_de_verificar, ["analizar", "visualizar"])
    g.add_edge("visualizar", "reportar")
    g.add_edge("reportar", END)
    return g.compile(name="analista", checkpointer=checkpointer)


@dataclass
class PlanApproval:
    """El flujo está pausado esperando que una persona apruebe o edite el plan."""

    thread_id: str
    question: str
    plan: list[str]


class PipelineNotFound(LookupError):
    pass


def run_pipeline(
    question: str,
    ingest: IngestResult,
    runner: SQLRunner,
    llm: BaseChatModel,
    llm_small: BaseChatModel,
    config: dict | None = None,
    *,
    checkpointer: Any = None,
    thread_id: str | None = None,
    approve_plan: bool = False,
) -> PipelineResult | PlanApproval:
    """Corre el flujo completo.

    Con `checkpointer`, el estado se guarda con `thread_id` (se genera si no se da) y la
    corrida se puede reanudar con `resume_pipeline`. Con `approve_plan=True` (requiere
    checkpointer) devuelve un `PlanApproval` y espera a `resume_pipeline(..., plan=...)`.
    """
    if approve_plan and checkpointer is None:
        raise ValueError("aprobar el plan requiere un checkpointer: el flujo se pausa y se retoma")
    tracker = ModelTracker()
    graph = build_pipeline(llm, llm_small, runner, ingest.tables, checkpointer, tracker)
    thread_id = thread_id or uuid.uuid4().hex
    cfg = _config(config, tracker, thread_id if checkpointer is not None else None)
    profiles = profile_tables(ingest, runner)
    state = graph.invoke(
        {
            "question": question,
            "profile_text": render_profiles(profiles),
            "data_warnings": [w for p in profiles for w in p.warnings],
            "results": [], "attempts": [], "usage": [], "models": [],
            "approve_plan": approve_plan,
        },
        cfg,
    )
    return _outcome(state, thread_id if checkpointer is not None else None, graph, llm, llm_small)


def resume_pipeline(
    thread_id: str,
    ingest: IngestResult,
    runner: SQLRunner,
    llm: BaseChatModel,
    llm_small: BaseChatModel,
    checkpointer: Any,
    *,
    plan: list[str] | bool | None = None,
    config: dict | None = None,
) -> PipelineResult | PlanApproval:
    """Retoma un flujo guardado.

    - Pausado en la aprobación del plan: `plan=True` lo aprueba; una lista lo reemplaza.
    - Cortado por un error: sigue desde el último nodo completo (`plan` debe ser None).
    - Ya terminado: devuelve el resultado guardado, sin llamar a ningún modelo.
    """
    tracker = ModelTracker()
    graph = build_pipeline(llm, llm_small, runner, ingest.tables, checkpointer, tracker)
    cfg = _config(config, tracker, thread_id)
    snapshot = graph.get_state(cfg)
    if not snapshot.values:
        raise PipelineNotFound(f"no hay un flujo guardado con id {thread_id!r}")
    waiting = any(t.interrupts for t in snapshot.tasks)
    if not snapshot.next:
        return _outcome(snapshot.values, thread_id, graph, llm, llm_small)
    if plan is not None and not waiting:
        raise ValueError("este flujo no está esperando la aprobación de un plan")
    # Las consultas nuevas siguen la numeración de las que ya están en el estado.
    runner.continue_after(_last_query_id(snapshot.values))
    command = Command(resume=_validate_plan(plan)) if waiting else None
    state = graph.invoke(command, cfg)
    return _outcome(state, thread_id, graph, llm, llm_small)


class ModelTracker(BaseCallbackHandler):
    """Registra qué modelo respondió cada llamada (con respaldos, puede no ser el principal)."""

    def __init__(self) -> None:
        self._models: list[str] = []

    def on_llm_end(self, response, **kwargs: Any) -> None:
        for gens in response.generations:
            for g in gens:
                meta = getattr(getattr(g, "message", None), "response_metadata", None) or {}
                if meta.get("model_name"):
                    self._models.append(meta["model_name"])

    def peek(self) -> list[str]:
        return list(self._models)

    def drain(self) -> list[str]:
        out, self._models = self._models, []
        return out


def _config(config: dict | None, tracker: ModelTracker, thread_id: str | None) -> dict:
    cfg = {**(config or {}), "recursion_limit": 100}
    # Las trazas (tracing.py) pasan sus callbacks como lista; se suma el tracker sin tocarla.
    cfg["callbacks"] = [*(cfg.get("callbacks") or []), tracker]
    if thread_id is not None:
        cfg["configurable"] = {**cfg.get("configurable", {}), "thread_id": thread_id}
    return cfg


def _outcome(state: dict, thread_id: str | None, graph, llm, llm_small) -> PipelineResult | PlanApproval:
    pending = state.get("__interrupt__")
    if pending:
        return PlanApproval(thread_id=thread_id or "", question=state["question"], plan=list(state["plan"]))
    expected = {m for m in (model_name(llm), model_name(llm_small)) if m}
    used = set(state.get("models", []))
    return PipelineResult(
        question=state["question"],
        plan=state["plan"],
        plan_fallback=state.get("plan_fallback", False),
        results=state["results"],
        attempts=state["attempts"],
        report_markdown=state["report"],
        charts=state.get("charts", []),
        charts_fallback=state.get("charts_fallback", False),
        usage=[u for u in state["usage"] if u["input"] or u["output"]],
        thread_id=thread_id,
        fallback_models=sorted(used - expected) if expected else [],
    )


def _validate_plan(plan: list[str] | bool | None) -> list[str] | bool:
    if plan is None or plan is True:
        return True
    if plan is False or not isinstance(plan, list):
        raise ValueError("el plan tiene que ser True (aprobarlo) o una lista de subpreguntas")
    clean = [str(s).strip() for s in plan if str(s).strip()]
    if not 1 <= len(clean) <= MAX_SUBQUESTIONS:
        raise ValueError(f"el plan tiene que tener entre 1 y {MAX_SUBQUESTIONS} subpreguntas")
    return clean


def _last_query_id(state: dict) -> int:
    attempts = list(state.get("attempts", [])) + ([state["current"]] if state.get("current") else [])
    ids = [int(m.group(1)) for a in attempts for q in a.get("queries", [])
           if (m := re.fullmatch(r"q(\d+)", q["query_id"]))]
    return max(ids, default=0)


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
    # Las respuestas anteriores, recortadas. En la revisión estándar no van: cada chequeo es
    # independiente. Caso real (locales en venta, 12 columnas): las tres respuestas anteriores
    # completas, con sus tablas de filas, llevaron el pedido de la cuarta a más de 8.000 tokens,
    # el máximo por pedido de Groq en el plan gratuito, y la pregunta falló.
    previous = [r for r in state.get("results", []) if r["answer"]]
    if previous and not state.get("preloaded"):
        parts.append("Respuestas ya obtenidas (podés usarlas como contexto, pero citá solo tus consultas):")
        parts += [f"- {r['question']}: {_clip(r['answer'].respuesta, MAX_CONTEXT_ANSWER_CHARS)}" for r in previous]
    if state.get("feedback"):
        parts.append(state["feedback"])
    if not parts:
        return None
    return "Contexto (no es parte de los datos):\n" + "\n".join(parts)


MAX_CONTEXT_ANSWER_CHARS = 600
# La respuesta rechazada que vuelve al Analyst. Caso real (locales en venta): un borrador de
# 4.600 caracteres con tablas de filas, completo en la nota de revisión, llevó el pedido cerca
# del máximo de Groq. Los problemas señalados van siempre completos.
MAX_REVISION_ANSWER_CHARS = 1500


def _clip(text: str, n: int) -> str:
    return text if len(text) <= n else text[:n].rstrip() + " (…)"


def _revision_note(current: dict, critic: CriticResult) -> str:
    # Las preparadas no van: se vuelven a ejecutar y el Analyst las recibe con ids nuevos (por eso
    # también se sacan las marcas de tablas de la respuesta anterior).
    sqls = "\n".join(f"  {q['query_id']}: {q['sql']}" for q in current["queries"] if q["ok"] and not q.get("preparada"))
    previous = TABLE_MARK.sub("(tabla)", current["answer"].respuesta)
    return (
        "Un revisor rechazó tu intento anterior para esta pregunta. Rehacé el análisis "
        "corrigiendo lo que señala. El usuario no ve el intento anterior ni esta revisión: "
        "escribí la respuesta completa, como si fuera la primera, sin mencionar correcciones, "
        "errores previos ni al revisor.\n"
        f"Tu respuesta anterior: {_clip(previous, MAX_REVISION_ANSWER_CHARS)}\n"
        f"Consultas que habías hecho:\n{sqls or '  (ninguna)'}\n"
        f"{critic.feedback()}"
    )
