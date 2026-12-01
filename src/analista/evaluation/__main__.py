"""Evaluación: `uv run python -m analista.evaluation [opciones]`.

Ejemplos (cmd):
    uv run python -m analista.evaluation
    uv run python -m analista.evaluation --casos total,sucursal --sistemas multi
    uv run python -m analista.evaluation --modelo openai/gpt-oss-20b --sin-critic

Las respuestas del LLM se guardan en `.cache/llm.sqlite`: repetir la evaluación sin cambiar
prompts ni modelos no gasta tokens. Los resultados quedan en `evals/resultados/`.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from ..llm import DEFAULT_MODEL, DEFAULT_SMALL_MODEL, make_llm
from .cache import enable_cache
from .run import SYSTEMS, run_evaluation, save_results


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    load_dotenv()  # antes de leer los modelos por defecto del entorno
    parser = argparse.ArgumentParser(prog="python -m analista.evaluation")
    parser.add_argument("--sistemas", default=",".join(SYSTEMS), help="multi, base o ambos (separados por coma)")
    parser.add_argument("--casos", default="", help="ids de casos separados por coma (por defecto, todos)")
    parser.add_argument("--modelo", default=os.getenv("ANALISTA_MODEL", DEFAULT_MODEL))
    parser.add_argument("--modelo-chico", default=os.getenv("ANALISTA_SMALL_MODEL", DEFAULT_SMALL_MODEL))
    parser.add_argument("--sin-critic", action="store_true", help="no evaluar el Critic con errores plantados")
    parser.add_argument("--sin-cache", action="store_true", help="no usar la caché de respuestas del LLM")
    parser.add_argument("--salida", default="evals/resultados")
    args = parser.parse_args(argv)

    systems = tuple(s.strip() for s in args.sistemas.split(",") if s.strip())
    unknown = set(systems) - set(SYSTEMS)
    if unknown:
        parser.error(f"sistemas desconocidos: {', '.join(sorted(unknown))}")
    cache = None if args.sin_cache else enable_cache(Path(".cache") / "llm.sqlite")

    report = run_evaluation(
        # Sin modelos de respaldo: la evaluación compara siempre los mismos modelos.
        make_llm(args.modelo, fallbacks=False), make_llm(args.modelo_chico, fallbacks=False),
        args.modelo, args.modelo_chico,
        work_dir=Path(".cache") / "eval", systems=systems,
        case_ids=[c.strip() for c in args.casos.split(",") if c.strip()] or None,
        critic=not args.sin_critic, cache=cache,
    )
    json_path, md_path = save_results(report, Path(args.salida))
    print(f"\nResultados: {md_path}\nDetalle:    {json_path}")
    if report.detenida:
        print(f"Evaluación incompleta: {report.detenida[:200]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
