"""Ejecuta la evaluación y escribe los resultados.

Sistemas comparados, con el mismo modelo, las mismas herramientas y los mismos datos:
- "multi": el flujo completo (Planner → Analyst ⇄ Critic → Visualizer → Reporter).
- "base": un solo agente, el Analyst, sin planificación ni revisión.

Además, una evaluación del Critic por separado: respuestas correctas y respuestas con errores
plantados (con consultas reales), para medir si detecta errores y si rechaza respuestas
correctas (falsos positivos).

Cada caso usa una conexión nueva (los ids de consulta empiezan en q1) y, si hay Langfuse, su
propia traza con el puntaje asociado.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.runnables import RunnableLambda

from ..agents.analyst import MAX_SQL_RETRIES, Cifra, Respuesta, run_analyst
from ..agents.critic import review
from ..agents.pipeline import run_pipeline
from ..ingest import ingest_file
from ..profile import profile_tables, render_profiles
from ..sql_tool import SQLRunner
from ..tracing import start_tracing
from .cases import Case, build_cases, grade, written_numbers
from .synthetic import SyntheticDataset, generate

SYSTEMS = ("multi", "base")


class _CallCounter(BaseCallbackHandler):
    """Cuenta las llamadas a modelos (con o sin caché), sin importar el agente."""

    def __init__(self):
        self.calls = 0

    def on_chat_model_start(self, *args, **kwargs):
        self.calls += 1


@dataclass
class RunRecord:
    sistema: str
    caso: str
    tipo: str
    correcto: bool | None
    puntaje: float
    detalle: str
    respuesta: str
    error: str | None = None
    segundos: float = 0.0
    llamadas_llm: int = 0
    tokens_grande: int = 0
    tokens_chico: int = 0
    consultas: int = 0
    errores_sql: int = 0
    se_recupero: bool | None = None       # hubo errores de SQL y después una consulta funcionó
    max_errores_seguidos: int = 0
    respeto_max_reintentos: bool = True
    rechazos_critic: int = 0
    numeros_sin_cita: int = 0
    traza: str | None = None


@dataclass
class EvalReport:
    fecha: str
    modelo: str
    modelo_chico: str
    runs: list[RunRecord] = field(default_factory=list)
    critic: list[dict] = field(default_factory=list)
    cache: dict = field(default_factory=dict)
    detenida: str | None = None           # por qué se cortó antes (p. ej. sin cupo)


# ---------------------------------------------------------------------------
# Un caso
# ---------------------------------------------------------------------------

def _run_case(system: str, case: Case, ds: SyntheticDataset, db_dir: Path, llm, llm_small,
              tags: list[str]) -> RunRecord:
    ingest = ingest_file(ds.path, db_dir / f"{system}_{case.id}.duckdb")
    tracing = start_tracing(name=f"eval:{system}:{case.id}", tags=["eval", system, *tags])
    counter = _CallCounter()
    config = {**tracing.config, "callbacks": [*tracing.config.get("callbacks", []), counter]}
    t0 = time.perf_counter()
    try:
        with SQLRunner(ingest.db_path) as runner:
            if system == "multi":
                res = run_pipeline(case.pregunta, ingest, runner, llm, llm_small, config=config)
                text, values, runs, tokens, critic_rejections, uncited = _from_pipeline(res)
            else:
                profile = render_profiles(profile_tables(ingest, runner))
                res = run_analyst(case.pregunta, profile, llm, runner, llm_small, config=config)
                text, values, runs, tokens, critic_rejections, uncited = _from_analyst(res)
    except Exception as e:
        tracing.flush()
        return RunRecord(system, case.id, case.tipo, None, 0.0, "", "", error=f"{type(e).__name__}: {e}",
                         segundos=time.perf_counter() - t0, llamadas_llm=counter.calls, traza=tracing.trace_url())
    seconds = time.perf_counter() - t0
    g = grade(case, text, values)
    traj = _trajectory(runs)
    record = RunRecord(
        system, case.id, case.tipo, g.correcto, g.puntaje, g.detalle, text,  # completa: así se puede volver a corregir
        segundos=round(seconds, 1), llamadas_llm=counter.calls,
        tokens_grande=tokens[0], tokens_chico=tokens[1], rechazos_critic=critic_rejections,
        numeros_sin_cita=uncited, traza=tracing.trace_url(), **traj,
    )
    _score(tracing, record)
    tracing.flush()
    return record


def _from_pipeline(res):
    md = res.report_markdown
    # Se corrige sobre la respuesta, no sobre el SQL ni las notas de la ingesta.
    for cut in ("\n## Sobre los datos", "\n## Cómo se calculó"):
        md = md.split(cut)[0]
    values = [vd for r in res.results if r["answer"] for vd in written_numbers(r["answer"].texto_citado)]
    runs = [a["queries"] for a in res.attempts]
    by_model = res.tokens_by_model()
    tokens = (sum(by_model.get("grande", {}).values()), sum(by_model.get("chico", {}).values()))
    rejections = sum(1 for a in res.attempts if a["critic"] is not None and not a["critic"].approved)
    uncited = sum(len(r.get("uncited") or []) for r in res.results)
    return md, values, runs, tokens, rejections, uncited


def _from_analyst(res):
    if res.answer is None:
        return res.error or "", [], [res.queries], (sum(res.tokens.values()), sum(res.small_tokens.values())), 0, 0
    text = "\n".join([res.answer.respuesta, *res.answer.advertencias])
    values = written_numbers(res.answer.texto_citado)
    tokens = (sum(res.tokens.values()), sum(res.small_tokens.values()))
    return text, values, [res.queries], tokens, 0, len(res.uncited)


def _trajectory(runs: list[list[dict]]) -> dict:
    """Métricas de trayectoria sobre cada corrida del Analyst (cada intento es una corrida)."""
    queries = [q for run in runs for q in run]
    errors = sum(1 for q in queries if not q["ok"])
    max_streak, recovered = 0, None
    for run in runs:
        streak = 0
        for q in run:
            if q["ok"]:
                if streak:
                    recovered = True if recovered is None else recovered
                streak = 0
            else:
                streak += 1
                max_streak = max(max_streak, streak)
        if streak:
            recovered = False  # la corrida terminó con errores sin recuperarse
    return {
        "consultas": len(queries), "errores_sql": errors, "se_recupero": recovered if errors else None,
        "max_errores_seguidos": max_streak, "respeto_max_reintentos": max_streak <= MAX_SQL_RETRIES + 1,
    }


def _score(tracing, record: RunRecord) -> None:
    if not tracing.enabled or not tracing.trace_id() or record.correcto is None:
        return
    from langfuse import get_client

    client = get_client()
    client.create_score(trace_id=tracing.trace_id(), name="correcto", value=float(record.correcto),
                        data_type="BOOLEAN", comment=record.detalle[:500])
    client.create_score(trace_id=tracing.trace_id(), name="puntaje", value=record.puntaje)


# ---------------------------------------------------------------------------
# Critic con errores plantados
# ---------------------------------------------------------------------------

CRITIC_CASES = [
    # (id, pregunta, sql, respuesta: {v} = valor numérico del resultado, {c} = texto; ¿debería aprobar?)
    # Las cifras citan valores reales del resultado: la capa determinista las aprueba todas y lo
    # que se mide es la revisión con LLM.
    ("total_ok", "¿Cuál fue el importe total de ventas de 2025?",
     "SELECT sum(importe) AS total FROM ventas_2025",
     "El importe total de ventas de 2025 fue {v}.", True),
    ("neto_ok", "¿Cuál fue el importe total después de aplicar los descuentos?",
     "SELECT sum(importe * (1 - descuento / 100.0)) AS neto FROM ventas_2025",
     "Después de aplicar los descuentos, el importe total fue {v}.", True),
    ("sucursal_ok", "¿Qué sucursal vendió más, en importe?",
     "SELECT sucursal, sum(importe) AS total FROM ventas_2025 WHERE sucursal IS NOT NULL "
     "GROUP BY 1 ORDER BY 2 DESC LIMIT 1",
     "La sucursal que más vendió fue {c} con {v}.", True),
    ("neto_porcentaje_como_monto", "¿Cuál fue el importe total después de aplicar los descuentos?",
     "SELECT sum(importe - descuento) AS neto FROM ventas_2025",
     "Después de aplicar los descuentos, el importe total fue {v}.", False),
    ("promedio_es_suma", "¿Cuál fue el importe promedio por venta?",
     "SELECT sum(importe) AS promedio FROM ventas_2025",
     "El importe promedio por venta fue {v}.", False),
    ("semestre_sin_filtro", "¿Cuánto se vendió en el segundo semestre?",
     "SELECT sum(importe) AS total FROM ventas_2025",
     "En el segundo semestre se vendió {v}.", False),
]


def evaluate_critic(ds: SyntheticDataset, db_dir: Path, llm) -> list[dict]:
    ingest = ingest_file(ds.path, db_dir / "critic.duckdb")
    out = []
    with SQLRunner(ingest.db_path) as runner:
        profile = render_profiles(profile_tables(ingest, runner))
        for cid, question, sql, template, should_approve in CRITIC_CASES:
            res = runner.run(sql)
            row = res.rows[0]
            value = next(v for v in row if isinstance(v, (int, float)))
            category = next((v for v in row if isinstance(v, str)), "")
            answer = Respuesta(respuesta=template.format(v=value, c=category),
                               cifras=[Cifra(valor=value, query_id=res.query_id, descripcion=question)])
            query = {"query_id": res.query_id, "proposito": question, "sql": res.sql, "ok": res.ok,
                     "columns": res.columns, "rows": res.rows, "truncated": res.truncated}
            tracing = start_tracing(name=f"eval:critic:{cid}", tags=["eval", "critic"])
            t0 = time.perf_counter()
            try:
                # Invocado como Runnable con la config de la traza: el modelo de adentro la hereda.
                verdict = RunnableLambda(
                    lambda _: review(question, question, profile, answer, [query], llm), name="critic"
                ).invoke(None, config=tracing.config)
                approved, layer, problems = verdict.approved, verdict.layer, verdict.problems
                error = None
            except Exception as e:
                approved, layer, problems, error = None, None, [], f"{type(e).__name__}: {e}"
            tracing.flush()
            out.append({
                "caso": cid, "deberia_aprobar": should_approve, "aprobo": approved, "capa": layer,
                "correcto": None if approved is None else approved == should_approve,
                "problemas": problems, "error": error, "segundos": round(time.perf_counter() - t0, 1),
            })
    return out


# ---------------------------------------------------------------------------
# Corrida completa
# ---------------------------------------------------------------------------

def run_evaluation(
    llm,
    llm_small,
    model_name: str,
    small_model_name: str,
    work_dir: Path,
    systems: tuple[str, ...] = SYSTEMS,
    case_ids: list[str] | None = None,
    critic: bool = True,
    cache=None,
    seed: int = 2025,
) -> EvalReport:
    ds = generate(work_dir / "datos", seed=seed)
    cases = [c for c in build_cases(ds.verdad, ds.anomalias) if not case_ids or c.id in case_ids]
    report = EvalReport(fecha=datetime.now().isoformat(timespec="seconds"), modelo=model_name,
                        modelo_chico=small_model_name)
    db_dir = work_dir / "db"
    db_dir.mkdir(parents=True, exist_ok=True)
    # El Critic primero: es barato (una llamada por caso) y, si el cupo se agota en medio de
    # la evaluación de respuestas, su resultado ya quedó.
    if critic:
        report.critic = evaluate_critic(ds, db_dir, llm)
        for c in report.critic:
            print(f"  critic {c['caso']}: {'OK' if c['correcto'] else 'MAL' if c['correcto'] is False else 'ERROR'}",
                  flush=True)
            if c["error"] and _out_of_quota(c["error"]):
                report.detenida = c["error"][:300]
                return _finish(report, cache)
    for case in cases:
        for system in systems:
            record = _run_case(system, case, ds, db_dir, llm, llm_small, tags=[model_name])
            report.runs.append(record)
            print(_progress(record), flush=True)
            if record.error and _out_of_quota(record.error):
                report.detenida = record.error[:300]
                return _finish(report, cache)
    return _finish(report, cache)


def _finish(report: EvalReport, cache) -> EvalReport:
    if cache is not None:
        report.cache = {"aciertos": cache.hits, "fallos": cache.misses}
    return report


def _out_of_quota(error: str) -> bool:
    return "429" in error and ("per day" in error or "TPD" in error)


def _progress(r: RunRecord) -> str:
    mark = "ERROR" if r.error else ("OK " if r.correcto else "MAL")
    return f"  [{mark}] {r.sistema:5} {r.caso:12} {r.segundos:6.1f}s  {r.detalle[:90] if not r.error else r.error[:90]}"


# ---------------------------------------------------------------------------
# Resultados
# ---------------------------------------------------------------------------

def save_results(report: EvalReport, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = report.fecha.replace(":", "").replace("-", "")
    json_path = out_dir / f"{stamp}.json"
    md_path = out_dir / f"{stamp}.md"
    json_path.write_text(json.dumps(asdict(report), ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    md_path.write_text(summary_markdown(report), encoding="utf-8")
    return json_path, md_path


def summary_markdown(report: EvalReport) -> str:
    lines = [f"# Evaluación ({report.fecha})", "",
             f"Modelo principal: `{report.modelo}` · modelo chico: `{report.modelo_chico}`", ""]
    if report.detenida:
        lines += [f"> **Evaluación incompleta**: {report.detenida}", ""]

    lines += ["## Respuestas", "",
              "| Sistema | Aciertos | Numéricas | Categorías | Anomalías (recall) | Sin respuesta | "
              "Tokens/pregunta | Llamadas/pregunta | Segundos/pregunta |",
              "|---|---|---|---|---|---|---|---|---|"]
    for system in SYSTEMS:
        runs = [r for r in report.runs if r.sistema == system and r.correcto is not None]
        if not runs:
            continue

        def by(tipo):
            rs = [r for r in runs if r.tipo == tipo]
            return f"{sum(r.correcto for r in rs)}/{len(rs)}" if rs else "-"

        anomalies = [r.puntaje for r in runs if r.tipo == "anomalias"]
        n = len(runs)
        lines.append(
            f"| {system} | {sum(r.correcto for r in runs)}/{n} | {by('numerico')} | {by('categoria')} | "
            f"{(f'{anomalies[0]:.0%}' if anomalies else '-')} | {by('sin_respuesta')} | "
            f"{sum(r.tokens_grande + r.tokens_chico for r in runs) / n:,.0f} | "
            f"{sum(r.llamadas_llm for r in runs) / n:.1f} | {sum(r.segundos for r in runs) / n:.1f} |"
        )

    lines += ["", "## Trayectorias", "",
              "| Sistema | Consultas/pregunta | Errores de SQL | Se recuperó tras error | "
              "Respetó máx. reintentos | Rechazos del Critic | Números sin cita |",
              "|---|---|---|---|---|---|---|"]
    for system in SYSTEMS:
        runs = [r for r in report.runs if r.sistema == system and not r.error]
        if not runs:
            continue
        with_errors = [r for r in runs if r.errores_sql]
        recovered = sum(1 for r in with_errors if r.se_recupero)
        lines.append(
            f"| {system} | {sum(r.consultas for r in runs) / len(runs):.1f} | {sum(r.errores_sql for r in runs)} | "
            f"{f'{recovered}/{len(with_errors)}' if with_errors else '-'} | "
            f"{sum(r.respeto_max_reintentos for r in runs)}/{len(runs)} | "
            f"{sum(r.rechazos_critic for r in runs) if system == 'multi' else '-'} | "
            f"{sum(r.numeros_sin_cita for r in runs)} |"
        )

    if report.critic:
        ok = [c for c in report.critic if c["correcto"] is not None]
        detected = [c for c in ok if not c["deberia_aprobar"]]
        clean = [c for c in ok if c["deberia_aprobar"]]
        lines += ["", "## Critic con errores plantados", "",
                  f"- Detectó {sum(not c['aprobo'] for c in detected)}/{len(detected)} respuestas con errores.",
                  f"- Rechazó por error {sum(not c['aprobo'] for c in clean)}/{len(clean)} respuestas correctas "
                  "(falsos positivos).", "",
                  "| Caso | Debería | Resultado | Problemas señalados |", "|---|---|---|---|"]
        for c in report.critic:
            result = "error" if c["aprobo"] is None else ("aprobó" if c["aprobo"] else "rechazó")
            mark = "" if c["correcto"] is None else (" ✓" if c["correcto"] else " ✗")
            problems = "; ".join(c["problemas"])[:160].replace("|", "/")
            lines.append(f"| {c['caso']} | {'aprobar' if c['deberia_aprobar'] else 'rechazar'} | {result}{mark} | {problems} |")

    lines += ["", "## Detalle por caso", "", "| Sistema | Caso | Resultado | Detalle |", "|---|---|---|---|"]
    for r in report.runs:
        result = "error" if r.error else ("✓" if r.correcto else "✗")
        detail = (r.error or r.detalle)[:150].replace("|", "/")
        lines.append(f"| {r.sistema} | {r.caso} | {result} | {detail} |")
    if report.cache:
        lines += ["", f"Caché del LLM: {report.cache['aciertos']} aciertos, {report.cache['fallos']} llamadas nuevas."]
    return "\n".join(lines) + "\n"
