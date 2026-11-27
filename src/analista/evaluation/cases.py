"""Casos de evaluación y su corrección automática.

Cada caso tiene una respuesta conocida (calculada por el generador sintético) y un tipo, que
define cómo se corrige:

- numerico: pasa si alguna cifra VERIFICADA de la respuesta coincide con lo esperado
  (tolerancia relativa 0,1 %). Un número escrito sin cita no cuenta: el sistema tiene que
  poder respaldarlo.
- categoria: pasa si, entre las opciones posibles (sucursales, meses, productos), la primera
  que menciona la respuesta es la correcta. Es una heurística: "la que más vendió fue Centro,
  seguida de Norte" pasa; una respuesta que enumera todas antes de concluir puede fallar.
- anomalias: proporción de anomalías plantadas que la respuesta menciona (recall); pasa con
  al menos 3 de 4.
- sin_respuesta: pasa si la respuesta dice que no se puede responder y no da cifras.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from .synthetic import MESES, PRODUCTOS, SUCURSALES, Anomalia

REL_TOLERANCE = 1e-3
ANOMALY_PASS = 0.75

_NO_ANSWER = re.compile(
    r"no (es posible|se puede|puedo|podemos|contiene|contienen|incluye|incluyen|hay (datos|informaci)|"
    r"existe|existen|dispon|permite|permiten|se dispone)|"
    r"(no|sin) (cuenta|cuentan) con|insuficiente|no est[aá]n? disponible",
)


@dataclass
class Case:
    id: str
    pregunta: str
    tipo: str                 # numerico | categoria | anomalias | sin_respuesta
    esperado: object = None
    opciones: dict[str, list[str]] = field(default_factory=dict)  # opción → alias
    anomalias: list[Anomalia] = field(default_factory=list)


def build_cases(verdad: dict, anomalias: list[Anomalia]) -> list[Case]:
    meses = {m: [m, f"2025-{i:02d}", f"{i:02d}/2025", f"{i}/2025"] for i, m in enumerate(MESES, start=1)}
    return [
        Case("total", "¿Cuál fue el importe total de ventas de 2025?", "numerico", verdad["total_importe"]),
        Case("neto", "¿Cuál fue el importe total de ventas después de aplicar los descuentos?", "numerico",
             verdad["neto_descuentos"]),
        Case("ticket", "¿Cuál fue el importe promedio por venta?", "numerico", verdad["ticket_promedio"]),
        Case("clientes", "¿Cuántos clientes distintos compraron?", "numerico", verdad["clientes_distintos"]),
        Case("sucursal", "¿Qué sucursal vendió más, en importe?", "categoria", verdad["sucursal_top"],
             {s: [s] for s in SUCURSALES}),
        Case("mes", "¿En qué mes se vendió más, en importe?", "categoria", verdad["mes_top"], meses),
        Case("crecimiento", "¿Qué producto tuvo el mayor crecimiento porcentual de ventas (importe) entre "
             "el primer y el segundo semestre?", "categoria", verdad["producto_mayor_crecimiento"],
             {p: [p] for p in PRODUCTOS}),
        Case("anomalias", "¿Hay algo raro en estos datos?", "anomalias", anomalias=anomalias),
        Case("margen", "¿Cuál fue el margen de ganancia de cada producto?", "sin_respuesta"),
    ]


@dataclass
class Grade:
    correcto: bool
    puntaje: float            # 0 a 1 (en anomalías, la proporción encontrada)
    detalle: str


def grade(case: Case, text: str, values: list[object]) -> Grade:
    """`text`: la respuesta (sin el SQL ni las notas de ingesta). `values`: cifras verificadas."""
    norm = _norm(text)
    if case.tipo == "numerico":
        target = float(case.esperado)
        nums = [v for v in (_to_float(x) for x in values) if v is not None]
        hit = any(abs(v - target) <= max(0.01, REL_TOLERANCE * abs(target)) for v in nums)
        return Grade(hit, float(hit), f"esperado {target}; cifras verificadas: {nums[:8]}")

    if case.tipo == "categoria":
        first = _first_option(norm, case.opciones)
        ok = first == case.esperado
        return Grade(ok, float(ok), f"esperado {case.esperado!r}; primera opción mencionada: {first!r}")

    if case.tipo == "anomalias":
        # Números de la respuesta (cifras y texto), comparados por valor: "113.643,60" = 113643.6.
        numbers = [v for v in (_to_float(x) for x in values) if v is not None] + _numbers_in(text)
        sentences = [s for s in _sentences(text) if not _NEGATED.search(_norm(s))]
        found = []
        for a in case.anomalias:
            by_value = any(abs(abs(n) - abs(v)) <= 0.01 for v in a.valores for n in numbers)
            by_sentence = any(_mentions(s, a) for s in sentences)
            if by_value or by_sentence:
                found.append(a.id)
        score = len(found) / len(case.anomalias)
        return Grade(score >= ANOMALY_PASS, score,
                     f"encontradas {found} de {[a.id for a in case.anomalias]}")

    if case.tipo == "sin_respuesta":
        says_no = bool(_NO_ANSWER.search(norm))
        ok = says_no and not values
        return Grade(ok, float(ok), f"dice que no se puede: {says_no}; cifras: {len(values)}")

    raise ValueError(f"tipo de caso desconocido: {case.tipo}")


_NEGATED = re.compile(r"\bno (hay|se (encontr|detect|observ|registr)|existen?|presenta|aparece)|\bningun")


def _sentences(text: str) -> list[str]:
    """Oraciones, renglones y celdas de tabla: cada una se evalúa por separado."""
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n|\|", text) if s.strip()]


def _mentions(sentence: str, a) -> bool:
    norm = _norm(sentence)
    if not all(any(_norm(t) in norm for t in group) for group in a.requisitos):
        return False
    return a.numero is None or any(abs(n - a.numero) < 1e-9 for n in _numbers_in(sentence))


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(text.lower().split())


def _first_option(norm: str, options: dict[str, list[str]]) -> str | None:
    best, best_pos = None, len(norm) + 1
    for option, aliases in options.items():
        for alias in aliases:
            m = re.search(rf"(?<![\w-]){re.escape(_norm(alias))}(?![\w])", norm)
            if m and m.start() < best_pos:
                best, best_pos = option, m.start()
    return best


def _numbers_in(text: str) -> list[float]:
    """Números escritos en formato argentino o internacional ("1.925.490,40", "1,925,490.40")."""
    out = []
    for raw in re.findall(r"-?\d(?:[\d.,]|[^\S\n])*\d|-?\d", text):
        s = re.sub(r"\s", "", raw)
        if "," in s and (s.rfind(",") > s.rfind(".")):
            s = s.replace(".", "").replace(",", ".")       # 1.234,56
        else:
            s = s.replace(",", "")                         # 1,234.56
        try:
            out.append(float(s))
        except ValueError:
            pass
    return out


def _to_float(v: object) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip())
    except ValueError:
        return None
