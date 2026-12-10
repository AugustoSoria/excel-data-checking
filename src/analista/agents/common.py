"""Auxiliares compartidos por los agentes."""

from __future__ import annotations

import re
import unicodedata
from typing import TypeVar

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage
from pydantic import BaseModel, ValidationError

from ..sql_tool import fmt_value

T = TypeVar("T", bound=BaseModel)

# Marca de cita en los textos de los agentes: "127.466,35 [q1]" o "[q1, q3]".
CITATION = re.compile(r"\s*\[\s*(q\d+)(\s*,\s*q\d+)*\s*\]")
_WARNINGS_HEADING = re.compile(r"^\W*advertencias?\W*:?\W*$|^\W*advertencias?\s*:", re.IGNORECASE | re.MULTILINE)


# Variantes de cita que usan los modelos en lugar de "[q1]": "【q1】" (el formato nativo de
# los modelos de OpenAI), "[**q1**]" o "[y proviene de la consulta **q9**]". Un enlace
# Markdown "[texto](url)" no es una cita: el corchete de cierre va seguido de "(".
_CITATION_VARIANT = re.compile(r"[\[\u3010]([^\]\u3011\n]{0,80}?)[\]\u3011](?!\()")


def normalize_citations(text: str) -> str:
    """Convierte las variantes de cita a la forma canónica "[q1]" / "[q1, q2]"."""
    def fix(m: re.Match) -> str:
        ids = re.findall(r"\bq\d+\b", m.group(1))
        return f"[{', '.join(dict.fromkeys(ids))}]" if ids else m.group(0)
    return _CITATION_VARIANT.sub(fix, text)


def text_of(msg: AnyMessage) -> str:
    content = msg.content
    if isinstance(content, list):  # algunos proveedores devuelven bloques
        content = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
    return content or ""


def cited_ids(text: str) -> set[str]:
    return {qid for m in CITATION.finditer(text) for qid in re.findall(r"q\d+", m.group(0))}


def strip_citations(text: str) -> str:
    # "**[q3]**" (cita en negrita) se quita entera: si no, quedan unos "****" sueltos.
    # "(ver [q3])" no, pero "([q3])" sí: si no, queda un "()" suelto.
    text = re.sub(r"\s*\(\s*(?:" + CITATION.pattern + r"\s*)+\)", "", text)
    text = re.sub(r"\s*\*\*(" + CITATION.pattern + r")\s*\*\*", "", text)
    return CITATION.sub("", text).strip()


# ---------------------------------------------------------------------------
# Tablas citadas
# ---------------------------------------------------------------------------
# Una tabla que copia filas de un resultado se cita una vez, en el encabezado o en la línea
# anterior o siguiente ("Filas con importe negativo [q3]:", "Fuente: [q3]"), en lugar de citar
# cada celda. Sus números
# cuentan como citados y se verifican contra esa consulta (ver `table_figures`).

_SEPARATOR_ROW = re.compile(r"^\s*\|?[\s:|-]+\|?\s*$")
_MINUS = "-‑−"


def _caption_ids(line: str) -> set[str]:
    """Citas de la línea anterior o siguiente a una tabla que no acompañan a un número: en
    "El total fue 60 [q1]." la cita es del 60, no de la tabla."""
    ids = set()
    for m in CITATION.finditer(line):
        before = line[: m.start()].rstrip(" *_`")
        if not before or not (before[-1].isdigit() or before[-1] == "%"):
            ids |= set(re.findall(r"q\d+", m.group(0)))
    return ids


def cited_tables(text: str) -> list[tuple[int, int, int, list[str]]]:
    """(inicio de la tabla, inicio del cuerpo, fin, ids) de cada tabla citada, en posiciones
    de `text`. El encabezado no tiene datos: sus números ("3·IQR") no se verifican."""
    lines = text.split("\n")
    starts, pos = [], 0
    for ln in lines:
        starts.append(pos)
        pos += len(ln) + 1
    out, i = [], 0
    while i < len(lines):
        if not lines[i].lstrip().startswith("|"):
            i += 1
            continue
        j = i
        while j < len(lines) and lines[j].lstrip().startswith("|"):
            j += 1
        prev = next((lines[k] for k in range(i - 1, -1, -1) if lines[k].strip()), "")
        after = lines[j] if j < len(lines) and not (j + 1 < len(lines) and lines[j + 1].lstrip().startswith("|")) else ""
        ids = cited_ids(lines[i]) | _caption_ids(prev) | _caption_ids(after)
        body = i + 1
        if body < j and _SEPARATOR_ROW.match(lines[body]):
            body += 1
        if ids and body < j:
            out.append((starts[i], starts[body], starts[j - 1] + len(lines[j - 1]),
                        sorted(ids, key=lambda x: int(x[1:]))))
        i = j
    return out


def table_figures(text: str) -> list[tuple[str, list[float], list[str]]]:
    """Celdas numéricas del cuerpo de las tablas citadas que no tienen cita propia:
    (texto, interpretaciones posibles como número, ids de la tabla).

    Se evalúa la celda entera: solo cuenta si toda la celda es un número (con signo, $ o %).
    Una celda copiada de un resultado es un valor; "03-71234567-9" (un CUIT) o "2026-01-05"
    son textos, no los números 03, 71234567 y 9 (caso real: 8 advertencias falsas)."""
    out = []
    for _, start, end, ids in cited_tables(text):
        for row in text[start:end].split("\n"):
            for cell in row.strip().strip("|").split("|"):
                if CITATION.search(cell):
                    continue  # tiene su propia cita: la verifica la extracción de cifras
                m = _CELL_NUMBER.fullmatch(cell.strip().strip("*_` ").strip())
                if m:
                    sign = -1 if m.group(1) else 1
                    out.append((m.group(2), [sign * v for v in parse_number_variants(m.group(2))], ids))
    return out


def cited_table_rows(text: str) -> list[tuple[list[str], list[str], list[list[str]]]]:
    """(ids, encabezado, filas) de cada tabla citada; cada fila es la lista de sus celdas
    (texto tal como está). Para verificar las filas enteras, no solo las celdas sueltas."""
    out = []
    for start, body, end, ids in cited_tables(text):
        split = lambda line: [c.strip() for c in line.strip().strip("|").split("|")]  # noqa: E731
        header = split(text[start:body].split("\n")[0])
        rows = [split(r) for r in text[body:end].split("\n") if r.strip()]
        out.append((ids, header, rows))
    return out


def cell_number(cell: str) -> list[float] | None:
    """Interpretaciones de una celda que es un número entero ("**1.234,5**", "-3", "12 %"), o
    None si no lo es o tiene su propia cita."""
    if CITATION.search(cell):
        return None
    m = _CELL_NUMBER.fullmatch(cell.strip().strip("*_` ").strip())
    if not m:
        return None
    sign = -1 if m.group(1) else 1
    return [sign * v for v in parse_number_variants(m.group(2))]


def column_key(name: str) -> str:
    """Nombre comparable de una columna: "**Veces**" y "veces", "Año" y "ano"."""
    # Sin la cita: `cite_tables` la agrega en la última celda del encabezado ("veces [q1]").
    name = CITATION.sub("", name)
    plain = unicodedata.normalize("NFKD", name.strip().strip("*_` ")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", plain.lower()).strip("_")


# ---------------------------------------------------------------------------
# Tablas que inserta el informe
# ---------------------------------------------------------------------------
# En la revisión estándar el Analyst no copia las tablas: escribe la marca {{tabla q1}} y el
# Reporter pone ahí el resultado de esa consulta. Caso real (locales en venta): copiando a mano
# 46 filas de 13 columnas, el modelo puso la comuna en "veces" en 43 filas, y solo esa
# subpregunta gastó 52.000 tokens (la tabla se escribió dos veces).

TABLE_MARK = re.compile(r"\{\{tabla (q\d+)\}\}")
# Variantes que pueden escribir los modelos: "{tabla q1}", "[tabla: q1]", "**{{Tabla [q1]}}**".
_TABLE_MARK_VARIANT = re.compile(
    r"[*_`]*[\[{\u3010]{1,2}\s*tabla\s*:?\s*[\[\u3010]?\s*(q\d+(?:\s*,\s*q\d+)*)\s*[\]\u3011]?\s*[\]}\u3011]{1,2}[*_`]*[ \t]*[.:]?",
    re.IGNORECASE)


def table_mark(query_id: str) -> str:
    return "{{tabla " + query_id + "}}"


def table_ids(text: str) -> list[str]:
    """Las consultas cuya tabla inserta el informe, en orden."""
    return list(dict.fromkeys(TABLE_MARK.findall(text)))


def _mark_block(ids: list[str]) -> str:
    return "\n\n" + "\n\n".join(table_mark(i) for i in ids) + "\n\n"


def normalize_table_marks(text: str) -> str:
    """Lleva las variantes a "{{tabla q1}}", cada una sola en su línea. Va antes que
    `normalize_citations`, que leería "[tabla q1]" como una cita."""
    return _TABLE_MARK_VARIANT.sub(lambda m: _mark_block(re.findall(r"q\d+", m.group(1))), text)


def replace_copied_tables(text: str, queries: list[dict]) -> str:
    """Las tablas que el modelo copió igual de una consulta preparada se cambian por la marca:
    la que arma el código no puede tener errores de copia."""
    prepared = {q["query_id"] for q in queries if q["ok"] and q.get("preparada")}
    for start, _, end, ids in reversed(cited_tables(text)):
        if set(ids) <= prepared:
            text = text[:start] + _mark_block(ids) + text[end:]
    return text


def settle_table_marks(text: str, queries: list[dict]) -> str:
    """Deja una marca por tabla, sin las de consultas sin filas, y agrega al final (antes de
    las advertencias) las consultas preparadas con filas que el modelo no ubicó."""
    by_id = {q["query_id"]: q for q in queries if q["ok"]}
    body, _ = split_warnings(text)
    rest = text[len(body):]
    seen: set[str] = set()

    def keep(m: re.Match) -> str:
        qid = m.group(1)
        if qid in seen:
            return _MASK
        if not by_id.get(qid, {}).get("rows"):
            return ""
        seen.add(qid)
        return m.group(0)

    body = TABLE_MARK.sub(keep, body)
    # Con una tabla repetida se va también la línea que la anunciaba ("Algunos ejemplos son:").
    body = re.sub(r"(?:(?<=\n)|^)[^\n|]*:[*_ ]*\n+" + _MASK, "", body).replace(_MASK, "")
    missing = [i for i in table_ids(rest) if i not in seen and by_id.get(i, {}).get("rows")]
    missing += [i for i, q in by_id.items() if q.get("preparada") and q["rows"] and i not in seen | set(missing)]
    if missing:
        body = body.rstrip() + _mark_block(missing)
    return re.sub(r"\n{3,}", "\n\n", body + TABLE_MARK.sub("", rest)).strip()


def cite_tables(text: str, queries: list[dict], in_cells) -> str:
    """Cita las tablas sin cita cuyos números figuran todos en el resultado de una misma
    consulta (agrega "[qN]" al encabezado). Es la misma comprobación que la verificación: una
    tabla copiada de un resultado queda citada sin depender de que el modelo use el formato, y
    una con algún número que no está en ninguna consulta sigue sin cita.

    `in_cells(valor, celdas) -> bool` compara con la tolerancia de la verificación."""
    lines = text.split("\n")
    cited = {start for start, *_ in cited_tables(text)}
    cells = [(q["query_id"], [v for row in q["rows"] for v in row]) for q in queries if q["ok"]]
    pos, starts = 0, []
    for ln in lines:
        starts.append(pos)
        pos += len(ln) + 1
    i = 0
    while i < len(lines):
        if not lines[i].lstrip().startswith("|") or starts[i] in cited:
            i += 1
            continue
        j = i
        while j < len(lines) and lines[j].lstrip().startswith("|"):
            j += 1
        # Una cita provisoria en la línea anterior permite leer el cuerpo con `table_figures`.
        figures = table_figures("[q0]\n" + "\n".join(lines[i:j]))
        if figures:
            for qid, values in reversed(cells):  # la consulta más reciente primero
                if all(any(in_cells(v, values) for v in variants) for _, variants, _ in figures):
                    # Dentro de la última celda del encabezado, para no romper la tabla.
                    head = lines[i].rstrip()
                    lines[i] = head[:-1].rstrip() + f" [{qid}] |" if head.endswith("|") else head + f" [{qid}]"
                    break
        i = j
    return "\n".join(lines)


def parse_number_variants(raw: str) -> list[float]:
    """Interpretaciones de un número escrito en formato argentino o internacional. "1.234" es
    ambiguo (mil doscientos o uno coma dos): devuelve las dos."""
    s = re.sub(r"[   ]", "", raw.strip())
    if "." in s and "," in s:
        dec = "." if s.rfind(".") > s.rfind(",") else ","
        return [float(s.replace("," if dec == "." else ".", "").replace(dec, "."))]
    for sep in ".,":
        if sep in s:
            grouped = re.fullmatch(rf"\d{{1,3}}(\{sep}\d{{3}})+", s)
            if s.count(sep) > 1:
                return [float(s.replace(sep, ""))]
            as_decimal = float(s.replace(sep, "."))
            return [float(s.replace(sep, "")), as_decimal] if grouped else [as_decimal]
    return [float(s)]


# Fechas completas (05/01/2026, 2026-01-05) y año-mes (2026-01, 01/2026): no son cifras.
# El guion puede ser el común o el no separable (U+2011) que usan algunos modelos.
_SEP = "[-/." + chr(0x2011) + "]"
_DATE = re.compile(
    rf"\b\d{{1,4}}{_SEP}\d{{1,2}}{_SEP}\d{{1,4}}\b"
    rf"|\b(?:19|20)\d\d{_SEP}\d{{1,2}}\b"
    rf"|\b\d{{1,2}}{_SEP}(?:19|20)\d\d\b"
)
# Miles agrupados de a 3 ("127 466,35", "1.234,5") solo si no sigue otro dígito: así
# "12.3605" es un número y no "12.360" + "5". Un dígito pegado a letras ("Q1", "IVA21") no es
# una cifra.
_NUMBER_CORE = r"\d{1,3}(?:[ \u202f\u00a0.,]\d{3})+(?!\d)(?:[.,]\d+)?|\d+(?:[.,]\d+)?"
_NUMBER = re.compile(r"(?<![A-Za-z_\d])(?:" + _NUMBER_CORE + ")")
# Una celda de tabla que es un n\u00famero: signo opcional, "$" y "%" opcionales.
_CELL_NUMBER = re.compile(r"([-\u2011\u2212])?\s*\$?\s*(" + _NUMBER_CORE + r")\s*%?")
# Identificadores: 3 o m\u00e1s grupos de d\u00edgitos unidos por guiones (CUIT 20-12345678-3, tel\u00e9fonos).
# No son cifras, como las fechas.
_CODE = re.compile(r"\b\d+(?:[-\u2011]\d+){2,}\b")
_YEAR = re.compile(r"(19|20)\d\d")
_MASK = "\x00"


def _next_figure_start(matches: list[re.Match], i: int, default: int) -> int:
    """Dónde empieza el número siguiente al i-ésimo, salteando los años: en "Hay 150 clientes
    en 2025 [q1]" la cita es del 150 (los años no se citan, así que no pueden quedársela)."""
    for m in matches[i + 1:]:
        if not _YEAR.fullmatch(m.group(0).strip()):
            return m.start()
    return default


def uncited_numbers(text: str, exempt: str = "") -> list[str]:
    """Números del texto que no tienen una cita [qN] y no aparecen citados en otro lugar.

    Un número cuenta como citado si después de él, antes del siguiente número, salto de línea
    o separador de tabla, hay una marca [qN], o si está en una tabla citada (ver
    `cited_tables`). Quedan exentos los años, las fechas, los números
    que aparecen en `exempt` (p. ej. la pregunta: "importe mayor a 40.000") y los que el texto
    ya citó en otro lugar (repetir una cifra citada está bien). Se comparan por sus dígitos,
    así "127 466,35" y "127.466,35" cuentan como el mismo número.
    """
    # Las citas se enmascaran (sin cambiar posiciones) para que el "2" de "[q2]" no cuente
    # como un número; la máscara marca dónde había una cita.
    return list(dict.fromkeys(m.group(0).strip() for m in _uncited_matches(text, exempt)))


def number_digits(text: str) -> set[str]:
    """Los números de un texto, por sus dígitos: "127 466,35" y "127.466,35" son el mismo."""
    return {_digits(n) for n in _NUMBER.findall(_not_figures(text))}


def _uncited_matches(text: str, exempt: str) -> list[re.Match]:
    """Las apariciones de esos números, con sus posiciones en `text`."""
    clean = CITATION.sub(lambda m: _MASK * len(m.group(0)), _not_figures(text))
    matches = list(_NUMBER.finditer(clean))
    tables = [(a, b) for a, _, b, _ in cited_tables(text)]
    cited, uncited = set(), []
    for i, m in enumerate(matches):
        end = _next_figure_start(matches, i, len(clean))
        tail = re.split(r"[\n|]", clean[m.end():end], maxsplit=1)[0]
        if _MASK in tail or any(a <= m.start() < b for a, b in tables):
            cited.add(_digits(m.group(0)))
        else:
            uncited.append(m)
    exempt_digits = number_digits(exempt)
    return [m for m in uncited
            if _digits(m.group(0)) not in cited | exempt_digits and not _YEAR.fullmatch(m.group(0))]


# ---------------------------------------------------------------------------
# Citas que pone el código (consultas preparadas)
# ---------------------------------------------------------------------------

def result_numbers(q: dict, summary_only: bool = False) -> list[float]:
    """Los números de un resultado, también los conteos escritos en un texto armado por la
    consulta ("NO (1886), SI (168)"). `summary_only`: de un listado de filas, solo las columnas
    que calcula la consulta (totales, veces), no los datos de las filas."""
    cols = q.get("columns") or []
    computed = set(q.get("totales") or []) | set(q.get("calculadas") or [])
    in_text = set(q.get("conteos_en_texto") or [])
    out: list[float] = []
    for row in q["rows"]:
        for c, v in zip(cols, row):
            if summary_only and q.get("totales") and c not in computed:
                continue
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v:
                out.append(float(v))
            elif c in in_text and isinstance(v, str):
                out += [float(n) for n in re.findall(r"\((\d+)\)", v)]
    return out


def match_written(raw: str, numbers: list[float]) -> float | None:
    """El número del resultado que, redondeado o truncado a los decimales escritos, es `raw`."""
    for v, dec in _with_decimals(raw):
        for n in numbers:
            if abs(v - abs(n)) < 10 ** -dec - 1e-9:
                return n
    return None


def auto_cite(text: str, queries: list[dict], exempt: str = "") -> str:
    """Pone la cita a los números sin cita que figuran en el resultado de una consulta preparada.

    Caso real (locales en venta): el Analyst escribía bien los números pero sin citarlos. El
    pedido de que los cite reenvía toda la conversación, y además hacía consultas propias para
    recalcular lo que ya tenía: 55.000 de los 114.000 tokens de la corrida. Un número que no
    está en ningún resultado sigue sin cita y vuelve al modelo.

    Los números de menos de 4 dígitos solo se buscan en los resúmenes y totales: entre los datos
    de las filas, un 1 o un 14 aparecen siempre."""
    prepared = [q for q in queries if q["ok"] and q.get("preparada")]
    if not prepared:
        return text

    def source(raw: str) -> str | None:
        if _digits(raw) == "0":
            empty = next((q["query_id"] for q in prepared if not q["rows"]), None)
            if empty:
                return empty
        scopes = [True, False] if len(_digits(raw)) >= MIN_WRITTEN_DIGITS else [True]
        return next((q["query_id"] for summary in scopes for q in prepared
                     if match_written(raw, result_numbers(q, summary)) is not None), None)

    for m in reversed(_uncited_matches(text, exempt)):
        line = text[text.rfind("\n", 0, m.start()) + 1:m.start()]
        if line.lstrip().startswith("|"):
            continue  # una tabla se cita entera (ver `cite_tables`)
        qid = source(m.group(0))
        if qid:
            text = f"{text[:m.end()]} [{qid}]{text[m.end():]}"
    return text


# Lo que sigue a un número y lo vuelve un redondeo o un valor derivado ("14,7 millones",
# "12,5 %"): esos números no se comparan con la precisión con la que están escritos.
_UNIT_AFTER = re.compile(r"\s*(%|por\s*ciento|mil\b|mill|M\b|MM\b|k\b)", re.IGNORECASE)
MIN_WRITTEN_DIGITS = 4  # "5 sucursales [q1]" es un conteo del texto, no una celda


def written_figures(text: str, min_digits: int = MIN_WRITTEN_DIGITS, percents: bool = False) -> list[tuple[str, list[tuple[float, int]], list[str]]]:
    """Números escritos con su cita propia ("11.241.221,22 [q2]"): (texto, interpretaciones
    como (valor, decimales escritos), ids citados).

    Mismo criterio que `uncited_numbers` para saber a qué cita corresponde un número. Quedan
    afuera las tablas citadas (las verifica `table_figures`), los años, las fechas, los
    identificadores, los números de menos de `min_digits` dígitos y los seguidos de una unidad
    (`percents`: los porcentajes sí se incluyen)."""
    clean = CITATION.sub(lambda m: _MASK * len(m.group(0)), _not_figures(text))
    matches = list(_NUMBER.finditer(clean))
    tables = [(a, b) for a, _, b, _ in cited_tables(text)]
    out = []
    for i, m in enumerate(matches):
        raw = m.group(0)
        if len(_digits(raw)) < min_digits or _YEAR.fullmatch(raw):
            continue
        if any(a <= m.start() < b for a, b in tables):
            continue
        end = _next_figure_start(matches, i, len(clean))
        tail = re.split(r"[\n|]", clean[m.end():end], maxsplit=1)[0]
        unit = _UNIT_AFTER.match(tail)
        if _MASK not in tail or (unit and not (percents and unit.group(1)[0] in "%pP")):
            continue
        cite_at = m.end() + tail.index(_MASK)
        ids = cited_ids(text[cite_at:cite_at + tail.count(_MASK) + 1])
        if not ids:
            continue
        out.append((raw.strip(), _with_decimals(raw), sorted(ids)))
    return out


def _with_decimals(raw: str) -> list[tuple[float, int]]:
    """Cada interpretación de `parse_number_variants` con cuántos decimales tiene escritos."""
    s = re.sub(r"[   ]", "", raw.strip())
    last = max(s.rfind("."), s.rfind(","))
    after = len(s) - last - 1 if last >= 0 else 0
    integer = float(re.sub(r"[.,]", "", s))  # todos los separadores, de miles
    return [(v, 0 if v == integer else after) for v in parse_number_variants(raw)]


def _digits(n: str) -> str:
    return re.sub(r"\D", "", n).lstrip("0") or "0"


def split_warnings(text: str) -> tuple[str, str]:
    """Separa el cuerpo de una sección final "Advertencias:"."""
    m = _WARNINGS_HEADING.search(text)
    if not m:
        return text, ""
    return text[: m.start()].rstrip(), text[m.end():].strip()


def bullets(text: str) -> list[str]:
    items = [re.sub(r"^\s*[-*•\d.)]+\s*", "", ln).strip() for ln in text.splitlines()]
    return [strip_citations(i) for i in items if i]


LISTED_ROWS = 8  # filas que ve un modelo de un listado preparado (la tabla la inserta el informe)


def render_queries(
    queries: list[dict], max_rows: int | None = None, with_sql: bool = False, with_purpose: bool = False,
    extra_rows: dict[str, set[int]] | None = None, labeled: bool = False, with_explanation: bool = False,
) -> str:
    """`extra_rows`: por consulta, índices de filas que se muestran aunque pasen de `max_rows`
    (las que contienen las cifras citadas); las salteadas quedan marcadas.

    `labeled`: cada valor con el nombre de su columna ("direccion=1; en_galeria=4520"). El
    modelo chico, con una fila de 12 columnas separadas por "|", le asignaba los valores a la
    columna equivocada (decía que direccion tenía 0 nulos cuando tenía 1).

    De los listados de la revisión estándar (los que traen `totales`) se muestran solo las
    primeras filas: el total está en una columna y la tabla completa la inserta el informe."""
    parts = []
    for q in queries:
        head = f"[{q['query_id']}]"
        if with_sql:
            head += f" propósito: {q.get('proposito', '')}\n"
            if q.get("explicacion"):
                head += f"explicación para el usuario: {q['explicacion']}\n"
            # Las consultas de la revisión estándar las arma el código y son correctas por
            # construcción: su SQL (largo, con expresiones por columna) no aporta a la revisión.
            sql = "(armada por el sistema para la revisión estándar)" if q.get("preparada") else q["sql"]
            head += f"SQL: {sql}\nResultado:"
        elif with_purpose:
            head += f" {q.get('proposito', '')}:"
            if with_explanation and q.get("explicacion"):
                head += f"\nQué hace: {q['explicacion']}\nResultado:"
        all_rows = q["rows"]
        limit = len(all_rows) if max_rows is None else max_rows
        if q.get("totales"):
            limit = min(limit, LISTED_ROWS)
        keep = sorted(set(range(min(limit, len(all_rows))))
                      | {i for i in (extra_rows or {}).get(q["query_id"], set()) if i < len(all_rows)})
        lines = [head] if labeled else [head, " | ".join(q["columns"])]
        if not all_rows:
            # Dicho, no solo el encabezado: con el encabezado solo, el Analyst leyó una fila
            # ("1 fila contiene al menos un número negativo").
            lines.append("(ninguna fila)")
        prev = -1
        for i in keep:
            if i > prev + 1:
                lines.append(f"(… {i - prev - 1} filas sin mostrar; la siguiente es la fila {i + 1})")
            if labeled:
                lines.append(f"fila {i + 1}: " + "; ".join(
                    f"{c}={fmt_value(v)}" for c, v in zip(q["columns"], all_rows[i])))
            else:
                lines.append(" | ".join(fmt_value(v) for v in all_rows[i]))
            prev = i
        if q.get("truncated") or prev < len(all_rows) - 1:
            lines.append("(hay más filas)")
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


def json_block(text: str) -> str:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("la respuesta no contiene un objeto JSON")
    return text[start:end + 1]


def short_error(e: Exception) -> str:
    if isinstance(e, ValidationError):
        return "; ".join(f"{'.'.join(map(str, x['loc'])) or 'JSON'}: {x['msg']}" for x in e.errors()[:5])
    return str(e)


def sum_tokens(messages: list[AnyMessage]) -> dict[str, int]:
    total = {"input": 0, "output": 0}
    for m in messages:
        usage = getattr(m, "usage_metadata", None)
        if usage:
            total["input"] += usage.get("input_tokens", 0)
            total["output"] += usage.get("output_tokens", 0)
    return total


def add_tokens(a: dict[str, int], b: dict[str, int]) -> dict[str, int]:
    return {k: a.get(k, 0) + b.get(k, 0) for k in ("input", "output")}


def invoke_json(llm_json, prompt: list[AnyMessage], model: type[T], attempts: int = 2, check=None):
    """Llama a un modelo en modo JSON y valida la salida con `model` (y `check`, si se da).

    Si la salida no es válida, le devuelve el error al modelo y reintenta.
    Devuelve (objeto o None, último error o None, respuestas crudas para contar tokens).
    """
    replies: list[AIMessage] = []
    error = None
    for _ in range(attempts):
        reply = llm_json.invoke(prompt)
        replies.append(reply)
        try:
            obj = model.model_validate_json(json_block(text_of(reply)))
            if check:
                check(obj)
            return obj, None, replies
        except (ValidationError, ValueError) as e:
            error = short_error(e)
            prompt = [*prompt, reply, HumanMessage(f"El JSON no es válido: {error}. Corregilo.")]
    return None, error, replies


def _not_figures(text: str) -> str:
    """Borra fechas e identificadores (sin cambiar posiciones): no son cifras a verificar."""
    blank = lambda m: " " * len(m.group(0))  # noqa: E731
    return _DATE.sub(blank, _CODE.sub(blank, text))
