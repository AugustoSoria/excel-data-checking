"""Ingesta robusta de CSV / Excel / Parquet a una base DuckDB.

Problemas que resuelve (típicos de datos reales, por ejemplo datos.gob.ar o INDEC):
- Codificación: utf-8 (con o sin BOM), cp1252 o latin-1.
- Separador: `,` `;` tab o `|`, detectado por la consistencia de columnas.
- Números: coma decimal (1.234,56) o punto decimal (1,234.56), símbolos de moneda,
  porcentajes y negativos contables entre paréntesis.
- Fechas: dd/mm/aaaa, aaaa-mm-dd, mm/dd/aaaa, etc. Si dd/mm y mm/dd son ambos
  posibles, se asume dd/mm y se deja una advertencia.
- Filas de título antes del encabezado, notas al pie y filas de "Total".
- Encabezados raros: se normalizan a snake_case sin tildes y se guarda el original.
- Códigos con ceros a la izquierda (CUIT, códigos postales) se mantienen como texto.

Todo lo que se corrige o se descarta queda en `warnings`, para que el LLM y el usuario
sepan qué se hizo con sus datos.
"""

from __future__ import annotations

import csv
import io
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import duckdb
import pandas as pd

MAX_FILE_BYTES = 100 * 1024 * 1024  # 100 MB; la demo pública puede usar un límite menor

NULL_TOKENS = {
    "", "na", "n/a", "n.a.", "nan", "null", "none", "-", "--", "s/d", "sd", "#n/a",
    "#n/d", "#value!", "#valor!", "#div/0!", "#ref!", "...", "///",
}
DELIMITERS = [",", ";", "\t", "|"]
# Umbral para convertir una columna aunque algunos valores no se puedan interpretar.
PARTIAL_PARSE_RATIO = 0.95
PARTIAL_PARSE_MIN_VALUES = 20

_TOTAL_RE = re.compile(r"^\s*(sub)?totale?s?(\s+general)?\s*:?\s*$", re.IGNORECASE)
_CURRENCY_RE = re.compile(r"^(US\$|U\$S|USD|ARS|AR\$|\$|€|EUR)\s*", re.IGNORECASE)
_NUM_AR = re.compile(r"^(\d{1,3}(\.\d{3})+|\d+)(,\d+)?$")    # 1.234.567,89
_NUM_US = re.compile(r"^(\d{1,3}(,\d{3})+|\d+)(\.\d+)?$")    # 1,234,567.89
_SCI = re.compile(r"^\d+(\.\d+)?[eE][+-]?\d+$")
# Evidencia inequívoca de cada estilo (un "1.234" solo es ambiguo).
_EVID_AR = re.compile(r"^\d{1,3}(\.\d{3})+,\d+$|^\d+,\d{1,2}$|^\d+,\d{4,}$|^\d{1,3}(\.\d{3}){2,}$")
_EVID_US = re.compile(r"^\d{1,3}(,\d{3})+\.\d+$|^\d+\.\d{1,2}$|^\d+\.\d{4,}$|^\d{1,3}(,\d{3}){2,}$")

DATE_FORMATS = [
    "%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S",
    "%d/%m/%Y", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M",
    "%m/%d/%Y", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M",
    "%d-%m-%Y", "%m-%d-%Y", "%d.%m.%Y", "%Y/%m/%d", "%d/%m/%y", "%m/%d/%y",
]


class IngestError(Exception):
    """El archivo no se pudo leer. El mensaje está pensado para mostrárselo al usuario."""


@dataclass
class ColumnInfo:
    name: str          # nombre normalizado (el que se usa en SQL)
    original: str      # encabezado tal como venía en el archivo
    kind: str          # integer | float | date | datetime | text
    unit: str | None = None  # "%" si los valores venían como porcentaje (5% → 5)


@dataclass
class TableInfo:
    name: str
    source: str                      # archivo (y hoja, si es Excel)
    columns: list[ColumnInfo]
    row_count: int
    warnings: list[str] = field(default_factory=list)


@dataclass
class IngestResult:
    db_path: Path
    tables: list[TableInfo]
    encoding: str | None = None
    delimiter: str | None = None


# ---------------------------------------------------------------------------
# Punto de entrada
# ---------------------------------------------------------------------------

def ingest_file(path: str | Path, db_path: str | Path) -> IngestResult:
    """Lee `path` y escribe una o más tablas en la base DuckDB `db_path` (se crea nueva)."""
    path = Path(path)
    db_path = Path(db_path)
    if not path.exists():
        raise IngestError(f"No existe el archivo: {path.name}")
    size = path.stat().st_size
    if size == 0:
        raise IngestError("El archivo está vacío.")
    if size > MAX_FILE_BYTES:
        raise IngestError(f"El archivo pesa {size / 1e6:.0f} MB; el máximo es {MAX_FILE_BYTES / 1e6:.0f} MB.")
    if db_path.exists():
        db_path.unlink()

    ext = path.suffix.lower()
    con = duckdb.connect(str(db_path))
    try:
        if ext in {".csv", ".tsv", ".txt"}:
            raw = path.read_bytes()
            text, encoding = decode_bytes(raw)
            rows, delimiter = parse_delimited(text)
            table = _rows_to_table(rows, table_name(path.stem), path.name, delimiter=delimiter)
            if encoding not in ("utf-8", "utf-8-sig"):
                table.warnings.insert(0, f"El archivo estaba en {encoding}; se convirtió a UTF-8.")
            _write_table(con, table)
            return IngestResult(db_path, [table.info], encoding, delimiter)
        if ext in {".xlsx", ".xlsm"}:
            infos = []
            used: set[str] = set()
            for sheet, rows in read_excel_rows(path).items():
                if not any(any(_is_filled(v) for v in r) for r in rows):
                    continue
                name = _dedupe(table_name(sheet), used)
                table = _rows_to_table(rows, name, f"{path.name} / hoja '{sheet}'", delimiter=None)
                _write_table(con, table)
                infos.append(table.info)
            if not infos:
                raise IngestError("El Excel no tiene hojas con datos.")
            return IngestResult(db_path, infos)
        if ext == ".parquet":
            name = table_name(path.stem)
            con.execute(f'CREATE TABLE "{name}" AS SELECT * FROM read_parquet(?)', [str(path)])
            cols = [ColumnInfo(c, c, _duck_kind(t)) for c, t in
                    con.execute(f'SELECT column_name, column_type FROM (DESCRIBE "{name}")').fetchall()]
            n = con.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]
            return IngestResult(db_path, [TableInfo(name, path.name, cols, n)])
        if ext == ".xls":
            raise IngestError("El formato .xls (Excel 97-2003) no está soportado: guardalo como .xlsx o .csv.")
        raise IngestError(f"Formato no soportado: '{ext}'. Usá CSV, XLSX o Parquet.")
    except Exception:
        con.close()
        db_path.unlink(missing_ok=True)
        raise
    finally:
        try:
            con.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Lectura cruda
# ---------------------------------------------------------------------------

def decode_bytes(raw: bytes) -> tuple[str, str]:
    """Decodifica probando utf-8 → cp1252 → latin-1 (latin-1 nunca falla)."""
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        if enc == "utf-8-sig":
            enc = "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"
        return text, enc
    raise AssertionError("inalcanzable: latin-1 decodifica cualquier secuencia de bytes")


def detect_delimiter(text: str, sample_lines: int = 50) -> str:
    """Elige el separador que da la cantidad de columnas más consistente (y > 1)."""
    lines = [ln for ln in text.splitlines() if ln.strip()][:sample_lines]
    sample = "\n".join(lines)
    best, best_score = ",", -1.0
    for d in DELIMITERS:
        widths = [len(r) for r in csv.reader(io.StringIO(sample), delimiter=d) if r]
        if not widths:
            continue
        mode, freq = Counter(widths).most_common(1)[0]
        if mode < 2:
            continue
        # Proporción de filas con el ancho modal, desempatando por más columnas.
        score = freq / len(widths) + mode * 1e-3
        if score > best_score:
            best, best_score = d, score
    return best


def parse_delimited(text: str) -> tuple[list[list[str]], str]:
    delimiter = detect_delimiter(text)
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    return rows, delimiter


def read_excel_rows(path: Path) -> dict[str, list[list[object]]]:
    try:
        sheets = pd.read_excel(path, sheet_name=None, header=None, dtype=object, engine="openpyxl")
    except Exception as e:  # archivo corrupto, protegido con contraseña, etc.
        raise IngestError(f"No se pudo abrir el Excel: {e}") from e
    out = {}
    for name, df in sheets.items():
        df = df.astype(object).where(df.notna(), None)
        out[str(name)] = df.values.tolist()
    return out


# ---------------------------------------------------------------------------
# De filas crudas a tabla tipada
# ---------------------------------------------------------------------------

@dataclass
class _Table:
    info: TableInfo
    df: pd.DataFrame

    @property
    def warnings(self) -> list[str]:
        return self.info.warnings


def _is_filled(v: object) -> bool:
    if v is None:
        return False
    if isinstance(v, float) and math.isnan(v):
        return False
    return not (isinstance(v, str) and v.strip() == "")


def _clean_cell(v: object) -> object:
    """Normaliza una celda: recorta espacios y convierte marcadores de nulo en None."""
    if not _is_filled(v):
        return None
    if isinstance(v, str):
        s = v.strip().replace(chr(0xA0), " ")  # espacio no separable
        return None if s.lower() in NULL_TOKENS else s
    return v


def _rows_to_table(rows: list[list[object]], name: str, source: str, delimiter: str | None) -> _Table:
    warnings: list[str] = []
    rows = [[_clean_cell(v) for v in r] for r in rows]
    # Quitar filas totalmente vacías.
    rows = [r for r in rows if any(v is not None for v in r)]
    if not rows:
        raise IngestError(f"{source}: no tiene datos.")

    header_idx = _find_header_row(rows)
    if header_idx > 0:
        warnings.append(f"Se ignoraron {header_idx} fila(s) antes del encabezado (títulos o notas).")
    width = max(len(r) for r in rows[header_idx:])
    rows = [list(r) + [None] * (width - len(r)) for r in rows]
    header, body = rows[header_idx], rows[header_idx + 1:]

    # Notas al pie: filas finales con una sola celda de texto ("Fuente: INDEC").
    footer = 0
    while body and sum(v is not None for v in body[-1]) == 1 and isinstance(
        next(v for v in body[-1] if v is not None), str
    ) and width > 1:
        body.pop()
        footer += 1
    if footer:
        warnings.append(f"Se ignoraron {footer} fila(s) de notas al pie.")

    # Filas de total/subtotal: si se dejan, duplican las sumas.
    kept = [r for r in body if not _is_total_row(r)]
    if len(kept) != len(body):
        warnings.append(
            f"Se excluyeron {len(body) - len(kept)} fila(s) de 'Total'/'Subtotal' para no contar dos veces."
        )
    body = kept

    # Columnas sin encabezado y sin datos: se descartan.
    keep_cols = [j for j in range(width) if header[j] is not None or any(r[j] is not None for r in body)]
    if len(keep_cols) < width:
        warnings.append(f"Se descartaron {width - len(keep_cols)} columna(s) vacías.")

    used: set[str] = set()
    columns: list[ColumnInfo] = []
    data: dict[str, pd.Series] = {}
    default_decimal_comma = delimiter == ";"
    for pos, j in enumerate(keep_cols, start=1):
        original = "" if header[j] is None else str(header[j]).strip()
        col = _dedupe(column_name(original, pos), used)
        values = [r[j] for r in body]
        series, kind, col_warnings = infer_column(values, default_decimal_comma)
        warnings.extend(f"Columna '{original or col}': {w}" for w in col_warnings)
        unit = "%" if kind in ("integer", "float") and _had_percent(values) else None
        columns.append(ColumnInfo(col, original or col, kind, unit))
        data[col] = series

    df = pd.DataFrame(data, index=range(len(body)))
    info = TableInfo(name=name, source=source, columns=columns, row_count=len(df), warnings=warnings)
    return _Table(info, df)


def _find_header_row(rows: list[list[object]], scan: int = 30) -> int:
    """La fila de encabezado es la primera fila "ancha".

    Las filas de título (p. ej. "Cuadro 1. Exportaciones por provincia") tienen una sola
    celda llena; el encabezado tiene casi tantas celdas como las filas de datos. No se exige
    que el encabezado sea texto: en tablas anchas suele ser "Provincia | 2019 | 2020 | ...".
    """
    filled = [sum(v is not None for v in r) for r in rows]
    modal_width = Counter(filled[: scan * 3]).most_common(1)[0][0]
    target = max(2, math.ceil(modal_width * 0.8)) if modal_width > 1 else 1
    for i in range(min(scan, len(rows))):
        if filled[i] >= target:
            return i
    return 0


def _is_total_row(row: list[object]) -> bool:
    """Una sola celda de texto que dice "Total"/"Subtotal"; el resto, números o vacío."""
    texts = [v for v in row if isinstance(v, str) and not _looks_numeric(v)]
    return len(texts) == 1 and bool(_TOTAL_RE.match(texts[0]))


def _looks_numeric(s: str) -> bool:
    # Todavía no se sabe el formato de la columna: vale cualquiera de los dos.
    return _parse_number(s, True) is not None or _parse_number(s, False) is not None


def _write_table(con: duckdb.DuckDBPyConnection, table: _Table) -> None:
    name = table.info.name
    df = table.df  # noqa: F841 (DuckDB lo toma por nombre)
    con.execute(f'CREATE TABLE "{name}" AS SELECT * FROM df')
    # Fijar tipos que DuckDB no puede deducir del DataFrame (fechas sin hora, columnas
    # de texto que quedaron todas vacías).
    for c in table.info.columns:
        if c.kind == "date":
            con.execute(f'ALTER TABLE "{name}" ALTER "{c.name}" TYPE DATE')
        elif c.kind == "text":
            con.execute(f'ALTER TABLE "{name}" ALTER "{c.name}" TYPE VARCHAR')


# ---------------------------------------------------------------------------
# Inferencia de tipos por columna
# ---------------------------------------------------------------------------

def infer_column(values: list[object], default_decimal_comma: bool) -> tuple[pd.Series, str, list[str]]:
    """Devuelve (serie tipada, tipo, advertencias)."""
    nonnull = [v for v in values if v is not None]
    if not nonnull:
        return pd.Series([None] * len(values), dtype=object), "text", []

    # Excel ya trae fechas como datetime.
    if all(isinstance(v, (datetime, date, pd.Timestamp)) for v in nonnull):
        ts = pd.to_datetime(pd.Series(values, dtype=object), errors="coerce")
        return _finish_dates(ts)

    strings = [v for v in nonnull if isinstance(v, str)]
    if _has_leading_zero_codes(strings):
        return _as_text(values), "text", []

    num = _try_numeric(values, nonnull, strings, default_decimal_comma)
    if num is not None:
        return num

    if strings and len(strings) == len(nonnull):
        dt = _try_dates(values, strings)
        if dt is not None:
            return dt

    return _as_text(values), "text", []


def _as_text(values: list[object]) -> pd.Series:
    def fmt(v: object) -> object:
        if v is None:
            return None
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return str(v)
    return pd.Series([fmt(v) for v in values], dtype=object)


def _had_percent(values: list[object]) -> bool:
    return any(isinstance(v, str) and v.rstrip().endswith("%") for v in values)


def _has_leading_zero_codes(strings: list[str]) -> bool:
    """'00123' o '0800...' son códigos: convertirlos a número pierde información."""
    return any(len(s) > 1 and s[0] == "0" and s.isdigit() for s in strings)


def _decimal_comma_for_column(strings: list[str], default: bool) -> tuple[bool, list[str]]:
    ar = us = 0
    for s in strings:
        core = _strip_number_decorations(s)
        if core is None:
            continue
        ar += bool(_EVID_AR.match(core))
        us += bool(_EVID_US.match(core))
    if ar and us:
        decimal_comma = ar >= us
        return decimal_comma, [
            f"mezcla formatos numéricos ({ar} valores con coma decimal y {us} con punto decimal); "
            f"se interpretó con {'coma' if decimal_comma else 'punto'} decimal."
        ]
    if ar:
        return True, []
    if us:
        return False, []
    ambiguous = [s for s in strings if re.search(r"\d[.,]\d{3}(?!\d)", s)]
    if ambiguous:
        return default, [
            f"separador ambiguo (ej.: {ambiguous[0]!r}); se interpretó "
            + ("'.' como miles y ',' como decimal." if default else "'.' como decimal y ',' como miles.")
        ]
    return default, []


def _strip_number_decorations(s: str) -> str | None:
    s = s.strip()
    s = _CURRENCY_RE.sub("", s).strip()
    if s.endswith("%"):
        s = s[:-1].strip()
    if s.startswith("(") and s.endswith(")"):
        s = s[1:-1].strip()
    if s[:1] in "+-":
        s = s[1:].strip()
    s = _CURRENCY_RE.sub("", s).strip()  # "-$ 100"
    return s or None


def _parse_number(s: str, decimal_comma: bool) -> float | int | None:
    raw = s.strip()
    negative = (raw.startswith("(") and raw.endswith(")")) or raw.lstrip("$ ").startswith("-") or raw.startswith("-")
    core = _strip_number_decorations(raw)
    if core is None:
        return None
    if decimal_comma and _NUM_AR.match(core):
        core = core.replace(".", "").replace(",", ".")
    elif not decimal_comma and _NUM_US.match(core):
        core = core.replace(",", "")
    elif _SCI.match(core):
        pass
    else:
        return None
    try:
        num = float(core)
    except ValueError:
        return None
    if "." not in core and "e" not in core.lower():
        num = int(core)
    return -num if negative else num


def _try_numeric(values, nonnull, strings, default_decimal_comma):
    if any(isinstance(v, bool) for v in nonnull):
        return None
    decimal_comma, warns = _decimal_comma_for_column(strings, default_decimal_comma)
    parsed: list[object] = []
    failed: list[str] = []
    percent = False
    for v in values:
        if v is None:
            parsed.append(None)
        elif isinstance(v, (int, float)):
            parsed.append(v)
        elif isinstance(v, str):
            n = _parse_number(v, decimal_comma)
            if n is None:
                failed.append(v)
            percent = percent or v.rstrip().endswith("%")
            parsed.append(n)
        else:
            return None
    ok = len(nonnull) - len(failed)
    if not _accept(ok, len(nonnull)):
        return None
    if failed:
        warns.append(_failed_msg(failed, "número"))
    if percent:
        warns.append("tenía valores con '%'; se guardaron como número de porcentaje (12,5% → 12.5).")
    # Entero si todo vino sin parte decimal: los strings "2,0" o "2.0" cuentan como decimales,
    # los float de Excel cuentan como enteros si su valor es entero (Excel no distingue).
    is_int = all(
        p is None or isinstance(p, int) or (isinstance(p, float) and p.is_integer() and not isinstance(o, str))
        for p, o in zip(parsed, values)
    )
    if is_int:
        return pd.Series([None if p is None else int(p) for p in parsed], dtype="Int64"), "integer", warns
    return pd.Series([None if p is None else float(p) for p in parsed], dtype="float64"), "float", warns


def _try_dates(values, strings):
    series = pd.Series([v for v in strings], dtype=object)
    results = []
    for fmt in DATE_FORMATS:
        parsed = pd.to_datetime(series, format=fmt, errors="coerce")
        ok = int(parsed.notna().sum())
        if ok:
            results.append((ok, fmt))
    if not results:
        return None
    best_ok = max(ok for ok, _ in results)
    if not _accept(best_ok, len(strings)):
        return None
    candidates = [fmt for ok, fmt in results if ok == best_ok]
    fmt = candidates[0]  # DATE_FORMATS pone dd/mm antes que mm/dd
    warns = []
    if any("%d/%m" in c for c in candidates) and any("%m/%d" in c for c in candidates):
        warns.append("fechas ambiguas (podrían ser dd/mm o mm/dd); se asumió dd/mm/aaaa.")
    full = pd.to_datetime(pd.Series(values, dtype=object), format=fmt, errors="coerce")
    failed = [v for v, p in zip(values, full) if v is not None and pd.isna(p)]
    if failed:
        warns.append(_failed_msg(failed, "fecha"))
    series_out, kind, more = _finish_dates(full)
    return series_out, kind, warns + more


def _finish_dates(ts: pd.Series):
    ts = ts.astype("datetime64[us]")
    valid = ts.dropna()
    date_only = bool(len(valid)) and bool((valid == valid.dt.normalize()).all())
    return ts, ("date" if date_only else "datetime"), []


def _accept(ok: int, total: int) -> bool:
    if total == 0 or ok == 0:
        return False
    if ok == total:
        return True
    return total >= PARTIAL_PARSE_MIN_VALUES and ok / total >= PARTIAL_PARSE_RATIO


def _failed_msg(failed: list[str], what: str) -> str:
    examples = ", ".join(repr(f) for f in list(dict.fromkeys(failed))[:3])
    return f"{len(failed)} valor(es) no se pudieron leer como {what} y quedaron vacíos (ej.: {examples})."


# ---------------------------------------------------------------------------
# Nombres
# ---------------------------------------------------------------------------

def column_name(original: str, position: int) -> str:
    s = unicodedata.normalize("NFKD", original).encode("ascii", "ignore").decode()
    s = re.sub(r"[^0-9a-zA-Z]+", "_", s).strip("_").lower()
    if not s:
        return f"col_{position}"
    if s[0].isdigit():
        s = f"c_{s}"
    return s


def table_name(raw: str) -> str:
    name = column_name(raw, 1)
    return "datos" if name == "col_1" else name


def _dedupe(name: str, used: set[str]) -> str:
    candidate, i = name, 2
    while candidate in used:
        candidate = f"{name}_{i}"
        i += 1
    used.add(candidate)
    return candidate


def _duck_kind(duck_type: str) -> str:
    t = duck_type.upper()
    if any(k in t for k in ("INT", "HUGEINT")):
        return "integer"
    if any(k in t for k in ("DOUBLE", "FLOAT", "DECIMAL", "REAL")):
        return "float"
    if t == "DATE":
        return "date"
    if "TIMESTAMP" in t:
        return "datetime"
    return "text"
