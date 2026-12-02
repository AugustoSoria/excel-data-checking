"""Markdown → PDF con fpdf2 (Python puro: no necesita bibliotecas del sistema).

La fuente es DejaVu Sans, que viene incluida con matplotlib: cubre acentos, ñ y símbolos
que las fuentes base de PDF (Helvetica, Courier) no tienen.
"""

from __future__ import annotations

import re
from pathlib import Path

import markdown
from fpdf.fonts import TextStyle

from .charts import INK, INK_SECONDARY

CODE_BG = "#f4f4f4"

_FONT_DIR = None


def _font_dir() -> Path:
    global _FONT_DIR
    if _FONT_DIR is None:
        import matplotlib

        _FONT_DIR = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    return _FONT_DIR


def markdown_to_pdf(md_text: str, images_dir: Path, out_path: Path) -> Path:
    from fpdf import FPDF

    html = markdown.markdown(_normalize(md_text), extensions=["tables", "fenced_code"])
    html = _absolute_images(html, images_dir)
    # Interlineado: sin esto las líneas de un párrafo casi se tocan.
    html = html.replace("<p>", '<p style="line-height:1.45">').replace("<li>", '<li style="line-height:1.4">')

    pdf = FPDF(format="A4")
    fonts = _font_dir()
    pdf.add_font("dejavu", "", fonts / "DejaVuSans.ttf")
    pdf.add_font("dejavu", "B", fonts / "DejaVuSans-Bold.ttf")
    pdf.add_font("dejavu", "I", fonts / "DejaVuSans-Oblique.ttf")
    pdf.add_font("dejavu", "BI", fonts / "DejaVuSans-BoldOblique.ttf")
    # Todas las variantes: un código dentro de negrita o cursiva (`**`q7`**`) pide la mono en
    # negrita; sin ella, el PDF entero fallaba.
    pdf.add_font("dejavumono", "", fonts / "DejaVuSansMono.ttf")
    pdf.add_font("dejavumono", "B", fonts / "DejaVuSansMono-Bold.ttf")
    pdf.add_font("dejavumono", "I", fonts / "DejaVuSansMono-Oblique.ttf")
    pdf.add_font("dejavumono", "BI", fonts / "DejaVuSansMono-BoldOblique.ttf")
    pdf.set_margins(18, 18, 18)
    pdf.set_auto_page_break(True, margin=18)
    pdf.add_page()
    pdf.set_font("dejavu", size=10)
    pdf.write_html(
        html,
        font_family="dejavu",
        li_prefix_color=INK_SECONDARY,
        tag_styles={
            # Títulos en tinta neutra (fpdf2 los pinta de rojo oscuro por defecto).
            "h1": TextStyle(font_family="dejavu", font_style="B", font_size_pt=17, color=INK, b_margin=1.5),
            "h2": TextStyle(font_family="dejavu", font_style="B", font_size_pt=13, color=INK, t_margin=5, b_margin=1.5),
            "h3": TextStyle(font_family="dejavu", font_style="B", font_size_pt=11, color=INK, t_margin=4, b_margin=1),
            "pre": TextStyle(font_family="dejavumono", font_size_pt=8.5, color=INK, fill_color=CODE_BG),
            "code": TextStyle(font_family="dejavumono", font_size_pt=8.5, color=INK),
        },
    )
    pdf.output(str(out_path))
    return out_path


def _normalize(md_text: str) -> str:
    # Espacios especiales que algunos modelos usan como separador de miles ("127 466,35").
    return md_text.replace(chr(0x202F), " ").replace(chr(0xA0), " ")


_CHART_FILE = re.compile(r"grafico_\d+\.png")


def _absolute_images(html: str, images_dir: Path) -> str:
    """Solo se incrustan los gráficos generados por la app (grafico_N.png en la carpeta del
    informe). El Markdown incluye texto de un LLM que leyó datos del usuario: sin este filtro,
    una instrucción inyectada podría hacer que el PDF incruste un archivo local del servidor
    (`![x](C:/...)` o un `<img>` en HTML). fpdf2 resuelve rutas desde el directorio actual, por
    eso las válidas se pasan a absolutas, con un ancho que entre en la página."""
    def fix(m: re.Match) -> str:
        src = re.search(r'src="([^"]*)"', m.group(0))
        name = src.group(1) if src else ""
        path = images_dir / name
        if not _CHART_FILE.fullmatch(name) or not path.is_file():
            return ""
        return f'<img src="{path.resolve().as_posix()}" width="480">'
    return re.sub(r"<img\b[^>]*>", fix, html, flags=re.IGNORECASE)
