"""Guardar un informe en una carpeta: Markdown, gráficos PNG y PDF.

    carpeta/
    ├── informe.md     (referencia a los gráficos por nombre)
    ├── informe.pdf
    └── grafico_1.png ...

Se separa del grafo a propósito: el grafo produce datos (texto y especificaciones de
gráficos); dibujar y escribir archivos es entrada/salida, y la interfaz web puede mostrar lo
mismo sin pasar por archivos.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .agents.pipeline import PipelineResult
from .charts import render_png
from .pdf import markdown_to_pdf


@dataclass
class SavedReport:
    folder: Path
    markdown: Path
    pdf: Path | None
    charts: list[Path] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def save_report(result: PipelineResult, folder: str | Path, pdf: bool = True) -> SavedReport:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    saved = SavedReport(folder=folder, markdown=folder / "informe.md", pdf=None)
    md = result.report_markdown

    for spec in result.charts:
        query = result.query(spec.query_id)
        try:
            saved.charts.append(render_png(spec, query, folder / spec.archivo))
        except Exception as e:  # un gráfico que falla no debe impedir guardar el informe
            saved.errors.append(f"No se pudo dibujar {spec.archivo}: {e}")
            md = md.replace(f"![{spec.titulo}]({spec.archivo})", f"*(No se pudo generar el gráfico «{spec.titulo}».)*")

    saved.markdown.write_text(md, encoding="utf-8")
    if pdf:
        try:
            saved.pdf = markdown_to_pdf(md, folder, folder / "informe.pdf")
        except Exception as e:
            saved.errors.append(f"No se pudo generar el PDF: {e}")
    return saved


def slugify(text: str, max_len: int = 60) -> str:
    """Nombre de carpeta a partir de la pregunta: '¿Qué rubro gastó más?' → 'que-rubro-gasto-mas'."""
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()
    return s[:max_len].rstrip("-") or "informe"
