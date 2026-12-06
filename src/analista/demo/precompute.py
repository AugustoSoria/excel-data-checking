"""Genera los informes precalculados de la demo (con trazas públicas en Langfuse).

    uv run python -m analista.demo.precompute [--datasets gastos,ventas] [--rehacer]

Gasta tokens de Groq (unos 100.000 en total). Corre sin modelos de respaldo, así cada
ejemplo muestra el modelo principal. Lo que ya está generado no se rehace, salvo con
--rehacer (o borrando su carpeta).

Además del informe, guarda eventos.json: el turno de cada agente, sus consultas y sus
llamadas a los modelos, con los tiempos reales. La interfaz los reproduce sin gastar tokens.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

from dotenv import load_dotenv


def main() -> int:
    load_dotenv(".env")
    from ..agents.pipeline import run_pipeline
    from ..ingest import ingest_file
    from ..llm import DEFAULT_MODEL, make_llm, make_small_llm
    from ..output import save_report
    from ..sql_tool import SQLRunner
    from ..tracing import is_enabled, start_tracing
    from .events import AgentEvents
    from .examples import DATASETS, PRECOMPUTED

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--datasets", default=",".join(d.slug for d in DATASETS))
    parser.add_argument("--rehacer", action="store_true", help="regenera aunque ya exista")
    args = parser.parse_args()
    wanted = {s.strip() for s in args.datasets.split(",") if s.strip()}

    llm, llm_small = make_llm(fallbacks=False), make_small_llm(fallbacks=False)
    for ds in (d for d in DATASETS if d.slug in wanted):
        for i, question in enumerate(ds.preguntas, start=1):
            folder = PRECOMPUTED / f"{ds.slug}-{i}"
            if (folder / "meta.json").exists() and not args.rehacer:
                print(f"ya está: {folder.name}")
                continue
            print(f"generando {folder.name}: {question}")
            work = Path(tempfile.mkdtemp())
            try:
                ingest = ingest_file(ds.path, work / "datos.duckdb")
                t0 = time.perf_counter()
                recorder = AgentEvents()
                with SQLRunner(ingest.db_path) as runner:
                    result, trace_url, tokens = _run_public(
                        lambda cfg: run_pipeline(question, ingest, runner, llm, llm_small,
                                                 {**cfg, "callbacks": [*cfg["callbacks"], recorder]}),
                        start_tracing(name="ejemplo", tags=["ejemplo", ds.slug]) if is_enabled() else None,
                    )
                seconds = time.perf_counter() - t0
                tmp = work / "informe"
                saved = save_report(result, tmp)
                if saved.errors:  # un gráfico o el PDF que falló: el ejemplo no se publica así
                    raise RuntimeError("; ".join(saved.errors))
                if folder.exists():
                    shutil.rmtree(folder)
                shutil.copytree(tmp, folder)
                (folder / "eventos.json").write_text(
                    json.dumps(recorder.events, ensure_ascii=False, default=str), encoding="utf-8")
                (folder / "meta.json").write_text(json.dumps({
                    "dataset": ds.slug, "pregunta": question, "fecha": dt.date.today().isoformat(),
                    "modelo": DEFAULT_MODEL, "tokens": tokens, "segundos": round(seconds, 1),
                    "traza": trace_url,
                }, ensure_ascii=False, indent=2), encoding="utf-8")
                print(f"  listo: {tokens} tokens, {seconds:.0f} s, traza: {trace_url or '(sin trazas)'}")
            except Exception as e:  # noqa: BLE001 - se informa y se sigue con el próximo
                print(f"  falló: {type(e).__name__}: {e}", file=sys.stderr)
                if "per day" in str(e):
                    print("Se agotó el cupo diario: seguí mañana (lo hecho queda).", file=sys.stderr)
                    return 1
            finally:
                shutil.rmtree(work, ignore_errors=True)
    return 0


def _run_public(run, tracing):
    """Corre `run(config)` y, si hay trazas, deja la traza pública. Devuelve (resultado,
    URL de la traza, tokens usados)."""
    from .service import TokenMeter

    meter = TokenMeter()
    if tracing is None:
        result = run({"callbacks": [meter]})
        return result, None, meter.total
    from langfuse import get_client

    lf = get_client()
    try:
        with lf.start_as_current_observation(name="ejemplo", as_type="chain"):
            lf.set_current_trace_as_public()
            trace_id = lf.get_current_trace_id()
            cfg = {**tracing.config, "callbacks": [*tracing.config["callbacks"], meter]}
            result = run(cfg)
    finally:
        tracing.flush()  # también si falló: la traza es lo que permite ver por qué
    return result, lf.get_trace_url(trace_id=trace_id), meter.total


if __name__ == "__main__":
    raise SystemExit(main())
