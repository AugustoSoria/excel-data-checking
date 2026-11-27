"""Auxiliares compartidos por los agentes."""

from __future__ import annotations

import re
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
    return CITATION.sub("", text).strip()


# Fechas completas (05/01/2026, 2026-01-05) y año-mes (2026-01, 01/2026): no son cifras.
# El guion puede ser el común o el no separable (U+2011) que usan algunos modelos.
_SEP = "[-/." + chr(0x2011) + "]"
_DATE = re.compile(
    rf"\b\d{{1,4}}{_SEP}\d{{1,2}}{_SEP}\d{{1,4}}\b"
    rf"|\b(?:19|20)\d\d{_SEP}\d{{1,2}}\b"
    rf"|\b\d{{1,2}}{_SEP}(?:19|20)\d\d\b"
)
# Miles agrupados de a 3 ("127 466,35", "1.234,5") solo si no sigue otro dígito: así
# "12.3605" es un número y no "12.360" + "5".
_NUMBER = re.compile(r"\d{1,3}(?:[ \u202f\u00a0.,]\d{3})+(?!\d)(?:[.,]\d+)?|\d+(?:[.,]\d+)?")
_YEAR = re.compile(r"(19|20)\d\d")
_MASK = "\x00"


def uncited_numbers(text: str, exempt: str = "") -> list[str]:
    """Números del texto que no tienen una cita [qN] y no aparecen citados en otro lugar.

    Un número cuenta como citado si después de él, antes del siguiente número, salto de línea
    o separador de tabla, hay una marca [qN]. Quedan exentos los años, las fechas, los números
    que aparecen en `exempt` (p. ej. la pregunta: "importe mayor a 40.000") y los que el texto
    ya citó en otro lugar (repetir una cifra citada está bien). Se comparan por sus dígitos,
    así "127 466,35" y "127.466,35" cuentan como el mismo número.
    """
    # Las citas se enmascaran (sin cambiar posiciones) para que el "2" de "[q2]" no cuente
    # como un número; la máscara marca dónde había una cita.
    clean = CITATION.sub(lambda m: _MASK * len(m.group(0)), _DATE.sub(lambda m: " " * len(m.group(0)), text))
    matches = list(_NUMBER.finditer(clean))
    cited, uncited = set(), []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(clean)
        tail = re.split(r"[\n|]", clean[m.end():end], maxsplit=1)[0]
        if _MASK in tail:
            cited.add(_digits(m.group(0)))
        else:
            uncited.append(m.group(0))
    exempt_digits = {_digits(n) for n in _NUMBER.findall(_DATE.sub(" ", exempt))}
    out = []
    for n in uncited:
        d = _digits(n)
        if d in cited or d in exempt_digits or _YEAR.fullmatch(n):
            continue
        out.append(n.strip())
    return list(dict.fromkeys(out))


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


def render_queries(queries: list[dict], max_rows: int | None = None, with_sql: bool = False) -> str:
    parts = []
    for q in queries:
        head = f"[{q['query_id']}]"
        if with_sql:
            head += f" propósito: {q.get('proposito', '')}\nSQL: {q['sql']}\nResultado:"
        rows = q["rows"] if max_rows is None else q["rows"][:max_rows]
        lines = [head, " | ".join(q["columns"])]
        lines += [" | ".join(fmt_value(v) for v in r) for r in rows]
        if q.get("truncated") or (max_rows is not None and len(q["rows"]) > max_rows):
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
