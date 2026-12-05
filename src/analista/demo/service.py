"""Lo que hace la demo por cada visitante, sin nada de HTTP (así se puede testear).

- Cada sesión tiene su carpeta de trabajo con un nombre aleatorio: el archivo subido, su base
  DuckDB, los checkpoints y el informe. Ninguna sesión ve la carpeta de otra.
- Las carpetas se borran después de `SESSION_TTL_S` sin uso (se revisa cada vez que se crea
  una sesión nueva).
- Las preguntas corren con checkpointer: el flujo se pausa para que el visitante apruebe el
  plan y se retoma después, en otra petición a la API.
"""

from __future__ import annotations

import io
import re
import shutil
import time
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from langchain_core.callbacks import BaseCallbackHandler

from ..agents.pipeline import PipelineResult, PlanApproval, resume_pipeline, run_pipeline
from ..checkpoints import open_checkpointer
from ..ingest import IngestResult, ingest_file
from ..sql_tool import SQLRunner

MAX_UPLOAD_MB = 2
MAX_EXCEL_UNPACKED_MB = 40
DUCKDB_MEMORY_LIMIT = "128MB"
SESSION_TTL_S = 2 * 3600
ALLOWED_EXTENSIONS = {".csv", ".tsv", ".txt", ".xlsx", ".xlsm"}

STEP_LABELS = {
    "planificar": "Planificando las subpreguntas…",
    "revision_estandar": "Corriendo la revisión estándar de los datos…",
    "analizar": "Analizando…",
    "ejecutar_sql": "Consultando los datos con SQL…",
    "verificar": "Verificando las cifras…",
    "visualizar": "Eligiendo los gráficos…",
    "reportar": "Escribiendo el informe…",
}


def validate_upload(name: str, size: int, data: bytes | None = None) -> str | None:
    """Mensaje de error para el visitante, o None si el archivo se puede procesar."""
    ext = Path(name).suffix.lower()
    if ext == ".xls":
        return "El formato .xls (Excel 97-2003) no está soportado: guardalo como .xlsx o .csv."
    if ext not in ALLOWED_EXTENSIONS:
        return "Subí un archivo CSV, TXT o Excel (.xlsx)."
    if size > MAX_UPLOAD_MB * 1024 * 1024:
        return f"El archivo supera el máximo de {MAX_UPLOAD_MB} MB de la demo."
    if size == 0:
        return "El archivo está vacío."
    if data is not None and ext in {".xlsx", ".xlsm"}:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                unpacked = sum(i.file_size for i in z.infolist())
        except zipfile.BadZipFile:
            return "El archivo no es un Excel válido."
        if unpacked > MAX_EXCEL_UNPACKED_MB * 1024 * 1024:
            return (f"El Excel tiene demasiados datos para la demo (más de {MAX_EXCEL_UNPACKED_MB} MB "
                    "al descomprimirlo).")
    return None


def cleanup_old(root: Path, ttl_s: float = SESSION_TTL_S, now: float | None = None) -> int:
    """Borra las carpetas de sesión sin uso hace más de `ttl_s`. Devuelve cuántas borró."""
    now = time.time() if now is None else now
    removed = 0
    for folder in root.glob("s-*"):
        try:
            if folder.is_dir() and now - _last_use(folder) > ttl_s:
                shutil.rmtree(folder, ignore_errors=True)
                removed += 1
        except OSError:
            continue  # otra sesión la está usando o ya se borró
    return removed


def _last_use(folder: Path) -> float:
    return max([folder.stat().st_mtime, *(p.stat().st_mtime for p in folder.rglob("*"))])


@dataclass
class Workspace:
    folder: Path
    ingest: IngestResult | None = None
    source: str | None = None  # nombre del archivo, para mostrarlo

    @classmethod
    def create(cls, root: Path) -> "Workspace":
        root.mkdir(parents=True, exist_ok=True)
        cleanup_old(root)
        folder = root / f"s-{uuid.uuid4().hex}"
        folder.mkdir()
        return cls(folder)

    def load(self, name: str, data: bytes) -> IngestResult:
        """Guarda el archivo (con un nombre fijo: el nombre del visitante no toca el disco) y
        lo ingiere en una base DuckDB nueva."""
        ext = Path(name).suffix.lower()
        stem = Path(name).stem or "datos"
        # El nombre de la tabla sale del nombre del archivo: se conserva, saneado.
        src = self.folder / "datos" / f"{_safe_stem(stem)}{ext}"
        src.parent.mkdir(exist_ok=True)
        for old in src.parent.iterdir():
            old.unlink()
        src.write_bytes(data)
        db = self.folder / f"datos-{uuid.uuid4().hex[:8]}.duckdb"
        self.ingest = ingest_file(src, db)
        self.source = name
        return self.ingest

    @property
    def checkpoints(self) -> Path:
        return self.folder / "checkpoints.sqlite"

    @property
    def source_file(self) -> Path | None:
        """El archivo tal como se subió (para descargarlo)."""
        files = list((self.folder / "datos").glob("*")) if self.ingest else []
        return files[0] if files else None

    def runner(self) -> SQLRunner:
        """Conexión de solo lectura a la base de la sesión. Siempre con la misma configuración:
        DuckDB no deja abrir una segunda conexión al mismo archivo con otra, y el visor de datos
        puede consultar mientras corre una pregunta."""
        if self.ingest is None:
            raise ValueError("todavía no hay datos cargados")
        return SQLRunner(self.ingest.db_path, memory_limit=DUCKDB_MEMORY_LIMIT)


# ---------------------------------------------------------------------------
# Visor de datos
# ---------------------------------------------------------------------------

PAGE_ROWS = 100


def table_page(ws: Workspace, table: str, offset: int = 0, limit: int = PAGE_ROWS,
               order: str | None = None, desc: bool = False, search: str = "") -> dict:
    """Una página de una tabla, tal como la consultan los agentes (ya limpia).

    `search`: texto en cualquier columna; si además se lee como número ("11.241.221,22"), busca
    ese valor en las columnas numéricas, para encontrar una cifra del informe. Los nombres de
    tabla y de columna se validan contra la ingesta: nunca llegan al SQL sin verificar."""
    from ..agents.common import parse_number_variants

    info = next((t for t in (ws.ingest.tables if ws.ingest else []) if t.name == table), None)
    if info is None:
        raise KeyError(table)
    cols = [c.name for c in info.columns]
    if order is not None and order not in cols:
        raise KeyError(order)
    q = lambda name: '"' + name.replace('"', '""') + '"'  # noqa: E731
    where, params = "", []
    search = search.strip()
    if search:
        like = "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        conds = [f"CAST({q(c)} AS VARCHAR) ILIKE ? ESCAPE '\\'" for c in cols]
        params += [like] * len(cols)
        try:
            numbers = parse_number_variants(search) if re.fullmatch(r"-?[\d.,\s]+", search) else []
        except ValueError:
            numbers = []
        numeric = [c.name for c in info.columns if c.kind in ("integer", "float")]
        for n in numbers:
            for c in numeric:
                conds.append(f"abs({q(c)} - ?) < 0.005")
                params.append(n)
        where = "WHERE " + " OR ".join(conds)
    sort = f"{q(order)} {'DESC' if desc else 'ASC'} NULLS LAST, rowid" if order else "rowid"
    limit = max(1, min(limit, PAGE_ROWS))
    offset = max(0, offset)
    with ws.runner() as r:
        total = r.con.execute(f"SELECT count(*) FROM {q(table)} {where}", params).fetchone()[0]
        rows = r.con.execute(
            f"SELECT rowid + 1, {', '.join(q(c) for c in cols)} FROM {q(table)} {where} "
            f"ORDER BY {sort} LIMIT {limit} OFFSET {offset}", params).fetchall()
    return {
        "tabla": table,
        "columnas": [{"nombre": c.name, "original": c.original, "tipo": c.kind, "unidad": c.unit}
                     for c in info.columns],
        "filas": [[_json_value(v) for v in row] for row in rows],  # la primera es el número de fila
        "total": int(total),
        "desde": offset,
    }


def _json_value(v: object) -> object:
    if v is None or isinstance(v, (bool, int, str)):
        return v
    if isinstance(v, float):
        return None if v != v else v  # NaN
    if hasattr(v, "isoformat"):
        return v.isoformat()
    try:
        return float(v)  # Decimal
    except (TypeError, ValueError):
        return str(v)


def _safe_stem(stem: str) -> str:
    clean = "".join(c if c.isalnum() or c in "-_" else "_" for c in stem)[:40].strip("_")
    return clean or "datos"


class TokenMeter(BaseCallbackHandler):
    """Suma los tokens de todas las llamadas a modelos (principal y respaldos)."""

    def __init__(self) -> None:
        self.total = 0

    def on_llm_end(self, response, **kwargs: Any) -> None:
        for gens in response.generations:
            for g in gens:
                usage = getattr(getattr(g, "message", None), "usage_metadata", None) or {}
                self.total += int(usage.get("total_tokens") or
                                  usage.get("input_tokens", 0) + usage.get("output_tokens", 0))


class Progress(BaseCallbackHandler):
    """Avisa qué paso del flujo empezó, con un texto para el visitante."""

    def __init__(self, notify: Callable[[str], None]) -> None:
        self.notify = notify
        self._last: str | None = None

    def on_chain_start(self, serialized, inputs, **kwargs: Any) -> None:
        label = STEP_LABELS.get(kwargs.get("name") or "")
        if label and label != self._last:
            self._last = label
            self.notify(label)


@dataclass
class Outcome:
    result: PipelineResult | PlanApproval
    tokens: int = 0


def ask(
    ws: Workspace,
    question: str,
    llm,
    llm_small,
    approve_plan: bool,
    progress: Callable[[str], None] | None = None,
    config: dict | None = None,
    meter: TokenMeter | None = None,
    thread_id: str | None = None,
) -> Outcome:
    """Empieza una pregunta. Con `approve_plan`, vuelve con el plan para aprobar.

    `thread_id`: lo elige quien llama, así puede reintentar con `resume` si la pregunta falla.

    `meter`: lo crea quien llama, así puede leer los tokens gastados aunque la pregunta
    falle a mitad de camino."""
    if ws.ingest is None:
        raise ValueError("todavía no hay datos cargados")
    meter = meter or TokenMeter()
    cfg = _with_callbacks(config, meter, progress)
    saver = open_checkpointer(ws.checkpoints)
    try:
        with ws.runner() as runner:
            result = run_pipeline(question, ws.ingest, runner, llm, llm_small, cfg,
                                  checkpointer=saver, approve_plan=approve_plan, thread_id=thread_id)
    finally:
        saver.conn.close()
    return Outcome(result, meter.total)


def resume(
    ws: Workspace,
    thread_id: str,
    llm,
    llm_small,
    plan: list[str] | bool | None = None,
    progress: Callable[[str], None] | None = None,
    config: dict | None = None,
    meter: TokenMeter | None = None,
) -> Outcome:
    """Retoma una pregunta: aprobada (o editada) o cortada por un error."""
    if ws.ingest is None:
        raise ValueError("todavía no hay datos cargados")
    meter = meter or TokenMeter()
    cfg = _with_callbacks(config, meter, progress)
    saver = open_checkpointer(ws.checkpoints)
    try:
        with ws.runner() as runner:
            result = resume_pipeline(thread_id, ws.ingest, runner, llm, llm_small, saver, plan=plan, config=cfg)
    finally:
        saver.conn.close()
    return Outcome(result, meter.total)


def _with_callbacks(config: dict | None, meter: TokenMeter, progress) -> dict:
    cfg = dict(config or {})
    handlers = [*(cfg.get("callbacks") or []), meter]
    if progress is not None:
        handlers.append(Progress(progress))
    cfg["callbacks"] = handlers
    return cfg
