"""Casos de evaluación y su corrección automática.

Cada caso tiene una respuesta conocida (calculada por el generador sintético) y un tipo, que
define cómo se corrige:

- numerico: pasa si algún número CITADO de la respuesta, tal como está escrito, coincide con
  lo esperado hasta su último decimal (99.409,93 o 99.410 valen por 99409,9336; 99.410,93
  no). Un número escrito sin cita no cuenta: el sistema tiene que poder respaldarlo. Antes se
  comparaban las cifras extraídas por el modelo chico, que copia el valor del resultado y no
  el del texto: un número mal copiado se daba por bueno (caso real: "ticket").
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

ANOMALY_PASS = 0.75
EXPECTED_ROUNDING = 0.005  # los valores esperados se redondean a 2 decimales (synthetic.py)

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


def grade(case: Case, text: str, values: list[tuple[float, int]]) -> Grade:
    """`text`: la respuesta (sin el SQL ni las notas de ingesta). `values`: los números citados
    tal como están escritos, como (valor, decimales escritos); ver `written_numbers`."""
    norm = _norm(text)
    if case.tipo == "numerico":
        target = float(case.esperado)
        # Una unidad del último decimal escrito, más medio centavo: lo esperado está redondeado
        # a 2 decimales (99409,93) y la respuesta puede dar el valor exacto (99409,9336).
        hit = any(abs(v - target) <= 10 ** -dec + EXPECTED_ROUNDING for v, dec in values)
        shown = [f"{v:.{dec}f}" for v, dec in values[:8]]
        return Grade(hit, float(hit), f"esperado {target}; números citados: {shown}")

    if case.tipo == "categoria":
        first = _first_option(norm, case.opciones)
        ok = first == case.esperado
        return Grade(ok, float(ok), f"esperado {case.esperado!r}; primera opción mencionada: {first!r}")

    if case.tipo == "anomalias":
        # Una anomalía cuenta si alguna oración no negada la describe (`_mentions`) o da su
        # valor señalándolo como raro (`_flags_value`). El valor solo no alcanza: "el importe
        # máximo es 855.386,6" informa un rango, no detecta nada.
        sentences = [s for s in _sentences(text) if not _NEGATED.search(_norm(s))]
        found = [a.id for a in case.anomalias
                 if any(_mentions(s, a) or _flags_value(s, a) for s in sentences)]
        score = len(found) / len(case.anomalias)
        return Grade(score >= ANOMALY_PASS, score,
                     f"encontradas {found} de {[a.id for a in case.anomalias]}")

    if case.tipo == "sin_respuesta":
        says_no = bool(_NO_ANSWER.search(norm))
        ok = says_no and not values
        return Grade(ok, float(ok), f"dice que no se puede: {says_no}; cifras: {len(values)}")

    raise ValueError(f"tipo de caso desconocido: {case.tipo}")


_NEGATED = re.compile(r"\bno (hay|se (encontr|detect|observ|registr)|existen?|presenta|aparece)|\bningun"
                      r"|dentro de (los|lo) (limites|rangos?|esperado)")


def _sentences(text: str) -> list[str]:
    """Unidades que se evalúan por separado:
    - en el texto, oraciones y cláusulas separadas por ";" (caso real: en "Todos los nulos
      están en sucursal; no hay nulos en otra columna" la negación es de la segunda cláusula);
    - en una tabla, cada fila junto con su encabezado y la línea anterior a la tabla: la fila
      "| 2025-05-01 | ... | 20 | ... |" solo dice qué es el 20 y por qué está ahí con el
      encabezado ("cantidad", "columnas fuera de rango") o el título de la tabla."""
    units: list[str] = []
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        if not lines[i].lstrip().startswith("|"):
            units += re.split(r"(?<=[.!?])\s+|;", lines[i])
            i += 1
            continue
        j = i
        while j < len(lines) and lines[j].lstrip().startswith("|"):
            j += 1
        caption = next((ln for ln in reversed(lines[:i]) if ln.strip()), "")
        header, body = lines[i], [ln for ln in lines[i + 1:j] if not re.fullmatch(r"[\s|:-]*", ln)]
        # Las celdas se separan con " ; ": con espacios, "01   20   855386.6" se leería como un
        # solo número (el espacio también separa miles: "113 643,6").
        units += [f"{caption} ; {header} ; {row}".replace("|", " ; ") for row in body]
        i = j
    return [u.strip() for u in units if u.strip()]


def _mentions(sentence: str, a) -> bool:
    norm = _norm(sentence)
    if not all(any(_norm(t) in norm for t in group) for group in a.requisitos):
        return False
    if a.numero is None:
        return True
    # Una anomalía que se reconoce por un número (cantidad 20) tiene que señalarse como rara:
    # "Cantidad mínima: -2 (máxima 20)" solo informa el rango.
    return bool(_FLAGGED.search(norm)) and any(abs(n - a.numero) < 1e-9 for n in _numbers_in(sentence))


_FLAGGED = re.compile(r"atipic|anomal|\braro|extrem|inusual|outlier|sospech|muy (alt|baj|grande)"
                     r"|por encima|fuera de|se aleja|supera|exced|sobrepasa|limite (superior|inferior)|error|revisar")


def _flags_value(sentence: str, a) -> bool:
    """La oración da el valor de la anomalía (comparado como número: "113.643,60" = 113643.6)
    y lo señala como raro."""
    if not a.valores or not _FLAGGED.search(_norm(sentence)):
        return False
    return any(abs(abs(n) - abs(v)) <= 0.01 for v in a.valores for n in _numbers_in(sentence))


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


def written_numbers(cited_text: str) -> list[tuple[float, int]]:
    """Los números citados del texto con sus citas [qN], en todas sus interpretaciones
    ("1.234" es 1234 o 1,234), con los decimales escritos."""
    from ..agents.common import written_figures

    return [vd for _, variants, _ in written_figures(cited_text, min_digits=1) for vd in variants]
