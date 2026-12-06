"""Gráficos: qué se puede graficar (reglas) y cómo se dibuja (matplotlib).

Separación clave: un gráfico es una ESPECIFICACIÓN (tipo, consulta, columnas, título),
independiente de cómo se dibuja. Hoy se dibuja con matplotlib a PNG (para el Markdown y el
PDF); la interfaz web podrá dibujar la misma especificación con una biblioteca interactiva.

Las reglas de `candidates` deciden qué gráficos son POSIBLES según la forma del resultado;
el Visualizer (LLM) solo elige entre esos. Así el modelo no puede pedir un gráfico imposible.

Estilo (guía de visualización): una sola serie por gráfico en un solo color, sin leyenda (el
título dice qué se grafica); categorías → barras horizontales ordenadas de mayor a menor con
el valor en la punta; tiempo → línea de 2 px con el último valor rotulado; grilla y ejes
discretos; los textos nunca usan el color de la serie.
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

MAX_BAR_CATEGORIES = 20
MIN_LINE_POINTS = 3
_GROUP_BY = re.compile(r"\bgroup\s+by\b", re.IGNORECASE)
MAX_CANDIDATES_PER_QUERY = 3

# Tokens de la guía de visualización (modo claro).
SERIES = "#257de0"
INK = "#191919"
INK_SECONDARY = "#666666"
GRID = "#e7e7e7"
BASELINE = "#c2c2c2"

_TEMPORAL = re.compile(r"^\d{4}-\d{2}(-\d{2})?([ T]\d{2}:\d{2}(:\d{2})?)?$")


class ChartSpec(BaseModel):
    tipo: Literal["barras", "linea"]
    query_id: str
    x: str              # columna de categorías o fechas
    y: str              # columna numérica
    titulo: str = Field(max_length=120)
    seccion: int = 0    # índice de la subpregunta bajo la que va el gráfico
    archivo: str = ""   # nombre del PNG (lo asigna el Reporter)
    primeras: int = 0   # barras: solo las primeras N filas del resultado (0 = todas)

    def describe(self, query: dict) -> str:
        kind = "barras" if self.tipo == "barras" else "línea"
        n = len(query["rows"])
        rows = f"las primeras {self.primeras} de {n} filas" if self.primeras else f"{n} filas"
        return f"{kind}: {self.y} por {self.x} ({self.query_id}, {rows})"


# ---------------------------------------------------------------------------
# Qué se puede graficar
# ---------------------------------------------------------------------------

def column_kind(values: list[object]) -> str:
    """numeric | temporal | text | empty, según los valores no nulos."""
    vals = [v for v in values if v is not None]
    if not vals:
        return "empty"
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals):
        return "numeric"
    if all(isinstance(v, str) and _TEMPORAL.match(v) for v in vals):
        return "temporal"
    return "text"


def candidates(query: dict) -> list[ChartSpec]:
    """Gráficos posibles para el resultado de una consulta (puede no haber ninguno)."""
    rows, cols = query["rows"], query["columns"]
    if not query.get("ok") or query.get("truncated") or len(rows) < 2 or len(cols) < 2:
        return []  # un solo valor no se grafica; un resultado truncado estaría incompleto
    if query.get("graficable") is False:
        return []  # p. ej. la revisión estándar: listados de filas y estadísticos (Q1, IQR) de
                   # columnas con unidades distintas, que en un gráfico no se pueden comparar
    if not _GROUP_BY.search(query.get("sql") or ""):
        return []  # un listado de filas sueltas no es un resumen: con 3 filas de fechas
                   # distintas, la regla de abajo armaba un gráfico de línea sin sentido
    kinds = [column_kind([r[i] for r in rows]) for i in range(len(cols))]
    # Un año en una columna entera ("anio", 2000…2026) es tiempo, no una cantidad. Caso real
    # (patentamientos por año): sin esto no había eje de tiempo y no se graficaba nada.
    kinds = ["temporal" if k == "numeric" and is_year_column(cols[i], [r[i] for r in rows]) else k
             for i, k in enumerate(kinds)]
    numeric = [i for i, k in enumerate(kinds) if k == "numeric"]
    out: list[ChartSpec] = []
    for xi, kind in enumerate(kinds):
        x_values = [r[xi] for r in rows]
        if kind not in ("temporal", "text") or len(set(map(str, x_values))) != len(x_values):
            continue  # con categorías repetidas son filas sueltas, no un resumen graficable
        for yi in numeric:
            line = kind == "temporal" and len(rows) >= MIN_LINE_POINTS
            # Más categorías de las que se leen en barras: solo las primeras (ver _shown_rows).
            # Caso real: 50 barrios y 24 provincias quedaban sin gráfico.
            first = MAX_BAR_CATEGORIES if not line and len(rows) > MAX_BAR_CATEGORIES else 0
            title = _default_title(query, cols[xi], cols[yi])
            if first:
                title = f"{title[:100]} (primeros {first})"
            out.append(ChartSpec(
                tipo="linea" if line else "barras", query_id=query["query_id"], x=cols[xi], y=cols[yi],
                titulo=title, primeras=first,
            ))
    return out[:MAX_CANDIDATES_PER_QUERY]


_ORDER_BY = re.compile(r"\border\s+by\b", re.IGNORECASE)
_YEAR_NAME = re.compile(r"(^|_)(anio|ano|a_o|year|ejercicio)(_|$)", re.IGNORECASE)


def is_year_column(name: str, values: list[object]) -> bool:
    vals = [v for v in values if v is not None]
    return bool(_YEAR_NAME.search(name)) and bool(vals) and all(
        isinstance(v, int) and not isinstance(v, bool) and 1900 <= v <= 2100 for v in vals)


def _shown_rows(spec: ChartSpec, query: dict, yi: int) -> list[list]:
    """Las filas que entran en el gráfico: todas, o las primeras N (en el orden de la consulta
    si tiene ORDER BY; si no, las de mayor valor)."""
    rows = query["rows"]
    if not spec.primeras or len(rows) <= spec.primeras:
        return rows
    if _ORDER_BY.search(query.get("sql") or ""):
        return rows[:spec.primeras]
    return sorted((r for r in rows if r[yi] is not None), key=lambda r: r[yi], reverse=True)[:spec.primeras]


def _default_title(query: dict, x: str, y: str) -> str:
    purpose = (query.get("proposito") or "").strip().rstrip(".")
    return (purpose[:1].upper() + purpose[1:])[:120] if purpose else f"{_label(y)} por {_label(x)}"


def _label(column: str) -> str:
    return column.replace("_", " ").strip().capitalize()


# ---------------------------------------------------------------------------
# Dibujo
# ---------------------------------------------------------------------------

def render_png(spec: ChartSpec, query: dict, path: str | Path) -> Path:
    import matplotlib

    matplotlib.use("Agg")  # sin ventana: corre en servidores y tests
    import matplotlib.pyplot as plt
    xi, yi = query["columns"].index(spec.x), query["columns"].index(spec.y)
    pairs = [(r[xi], r[yi]) for r in _shown_rows(spec, query, yi) if r[yi] is not None]
    if spec.tipo == "linea":
        # Un año entero (2025) se dibuja como fecha (2025-01-01): el eje lo rotula "2025".
        pairs = [(f"{x}-01-01" if isinstance(x, int) else x, y) for x, y in pairs]
    path = Path(path)

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
    if spec.tipo == "barras":
        pairs.sort(key=lambda p: p[1], reverse=True)  # mayor arriba
        labels = ["(sin dato)" if x is None else _shorten(str(x)) for x, _ in pairs]
        values = [float(v) for _, v in pairs]
        decimals = _series_decimals(values)
        fig, ax = plt.subplots(figsize=(7, 1.2 + 0.42 * len(values)))
        positions = list(range(len(values)))[::-1]
        ax.barh(positions, values, height=0.6, color=SERIES, zorder=2)
        ax.set_yticks(positions, labels)
        ax.axvline(0, color=BASELINE, linewidth=1, zorder=3)
        ax.xaxis.grid(True, color=GRID, linewidth=1, zorder=0)
        _compact_axis(ax.xaxis)
        span = (max(values + [0]) - min(values + [0])) or 1
        for pos, v in zip(positions, values):
            ax.text(v + (0.01 * span if v >= 0 else -0.01 * span), pos, fmt_number(v, decimals),
                    va="center", ha="left" if v >= 0 else "right", color=INK, fontsize=9)
        ax.set_xlim(min(values + [0]) - (0.12 * span if min(values) < 0 else 0),
                    max(values + [0]) + 0.15 * span)
        ax.tick_params(axis="y", length=0, colors=INK)
        ax.tick_params(axis="x", length=0, colors=INK_SECONDARY)
    else:
        import pandas as pd

        pairs.sort(key=lambda p: str(p[0]))
        xs = pd.to_datetime([x for x, _ in pairs])
        values = [float(v) for _, v in pairs]
        decimals = _series_decimals(values)
        fig, ax = plt.subplots(figsize=(7, 3.6))
        ax.plot(xs, values, color=SERIES, linewidth=2, solid_capstyle="round", solid_joinstyle="round",
                marker="o" if len(values) <= 24 else None, markersize=6,
                markeredgecolor="white", markeredgewidth=1.5, zorder=3)
        ax.annotate(fmt_number(values[-1], decimals), (xs[-1], values[-1]), xytext=(6, 0), textcoords="offset points",
                    va="center", color=INK, fontsize=9)
        ax.yaxis.grid(True, color=GRID, linewidth=1, zorder=0)
        _compact_axis(ax.yaxis)
        if min(values) < 0 < max(values):
            ax.axhline(0, color=BASELINE, linewidth=1)
        ax.tick_params(length=0, colors=INK_SECONDARY)
        _date_axis(ax, xs)
        ax.set_ylabel(_label(spec.y), color=INK_SECONDARY)

    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(BASELINE)
    ax.set_title(spec.titulo, loc="left", color=INK, fontsize=12, pad=12)
    fig.tight_layout()
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)
    return path


def fmt_number(v: float, decimals: int | None = None) -> str:
    """Formato argentino: 1.234,56. Con `decimals=None`: hasta 2 decimales, sin ceros de más."""
    if decimals is not None:
        s = f"{v:,.{decimals}f}"
    elif math.isclose(v, round(v)):
        s = f"{round(v):,}"
    else:
        s = f"{v:,.2f}".rstrip("0").rstrip(".")
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def _series_decimals(values: list[float]) -> int:
    """0 si todos los valores son enteros; si no, 2 para todos (15.755,50 y no 15.755,5)."""
    return 0 if all(math.isclose(v, round(v)) for v in values) else 2


_MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def _date_axis(ax, xs) -> None:
    """Marcas del eje según la granularidad de los datos: meses → "ene" (con el año abajo en
    la primera marca y cuando cambia); años → "2026"; días → "05 ene". Sin esto matplotlib
    pone marcas semanales en datos mensuales; y "ene 2025" en las 12 marcas se superponía."""
    monthly = all(d.day == 1 for d in xs)
    yearly = monthly and all(d.month == 1 for d in xs)
    step = max(1, math.ceil(len(xs) / 12))  # como máximo ~12 marcas
    ticks = list(xs)[::step]
    if yearly:
        labels = [str(d.year) for d in ticks]
    elif monthly:
        labels, year = [], None
        for d in ticks:
            labels.append(_MONTHS[d.month - 1] + (f"\n{d.year}" if d.year != year else ""))
            year = d.year
    else:
        labels = [f"{d.day:02d} {_MONTHS[d.month - 1]}" for d in ticks]
    ax.set_xticks(ticks, labels)


def fmt_compact(v: float, step: float | None = None) -> str:
    """Para ejes: 0 · 5.000 · 10 mil · 1,25 M.

    `step`: distancia entre marcas del eje. Los decimales alcanzan para mostrarla: con marcas
    cada 250 mil, 2,25 M no se muestra como "2,2 M" (caso real: dos marcas mal rotuladas)."""
    a = abs(v)
    unit, suffix = (1e6, " M") if a >= 1e6 else (1e3, " mil") if a >= 1e4 else (1, "")
    if step:
        decimals = len(f"{step / unit:.6f}".rstrip("0").split(".")[1]) if step / unit % 1 else 0
        return fmt_number(v / unit, min(decimals, 3)) + suffix
    return fmt_number(round(v / unit, 2)) + suffix


def _compact_axis(axis) -> None:
    """Marcas "redondas" (1, 2, 5 × 10ⁿ) con los decimales que pide su separación."""
    from matplotlib.ticker import FuncFormatter, MaxNLocator

    axis.set_major_locator(MaxNLocator(nbins=6, steps=[1, 2, 5, 10]))

    def label(v: float, _pos) -> str:
        locs = list(axis.get_majorticklocs())
        step = min((b - a for a, b in zip(locs, locs[1:]) if b > a), default=None)
        return fmt_compact(v, step)

    axis.set_major_formatter(FuncFormatter(label))


def _shorten(text: str, n: int = 32) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"
