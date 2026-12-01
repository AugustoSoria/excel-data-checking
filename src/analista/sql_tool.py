"""Ejecución segura de SQL sobre los datos del usuario.

Capas de seguridad (la más importante primero):
1. La base se abre con `read_only=True`: el motor rechaza cualquier escritura.
2. `enable_external_access=false`: un SELECT no puede leer archivos del servidor
   (`read_csv('/etc/passwd')`) ni hacer pedidos HTTP. Sin esto, "solo SELECT" no es seguro.
3. `lock_configuration=true`: la consulta no puede deshacer las opciones anteriores con SET.
4. Se valida con el parser de DuckDB que haya exactamente una sentencia y que sea SELECT.
5. Límites: memoria, hilos, tiempo (se interrumpe la consulta) y filas devueltas.

Así, aunque el LLM obedezca una instrucción inyectada en una celda, no tiene nada peligroso
que ejecutar.
"""

from __future__ import annotations

import itertools
import math
import threading
import time
from dataclasses import dataclass, field
from datetime import date, datetime, time as dtime, timedelta
from decimal import Decimal
from pathlib import Path

import duckdb

DEFAULT_MAX_ROWS = 200
DEFAULT_TIMEOUT_S = 10.0
DEFAULT_MEMORY_LIMIT = "512MB"
MAX_CELL_CHARS = 200

_ALLOWED = {duckdb.StatementType.SELECT}


@dataclass
class QueryResult:
    query_id: str
    sql: str
    ok: bool
    columns: list[str] = field(default_factory=list)
    rows: list[list[object]] = field(default_factory=list)
    truncated: bool = False       # hay más filas que `max_rows`
    error: str | None = None
    elapsed_s: float = 0.0

    def to_prompt(self) -> str:
        """Representación compacta para el LLM."""
        if not self.ok:
            return f"[{self.query_id}] ERROR: {self.error}"
        head = f"[{self.query_id}] {len(self.rows)} fila(s)" + (
            " (truncado: hay más filas, agregá filtros, agregaciones o LIMIT)" if self.truncated else ""
        )
        lines = [head, " | ".join(self.columns)]
        lines += [" | ".join(fmt_value(v) for v in r) for r in self.rows]
        return "\n".join(lines)


class SQLRunner:
    """Una conexión de solo lectura a la base de una sesión."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        max_rows: int = DEFAULT_MAX_ROWS,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        memory_limit: str = DEFAULT_MEMORY_LIMIT,
        # 1 hilo: resultados deterministas. Con 2, la misma consulta devolvía a veces otro
        # orden de filas u otros últimos decimales (sumas en paralelo); el modelo recibía otro
        # texto y la evaluación no se podía reproducir. Con archivos de hasta 100 MB no se nota.
        threads: int = 1,
    ) -> None:
        self.max_rows = max_rows
        self.timeout_s = timeout_s
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self.con = duckdb.connect(
            str(db_path),
            read_only=True,
            config={
                "enable_external_access": False,
                "autoinstall_known_extensions": False,
                "autoload_known_extensions": False,
                "memory_limit": memory_limit,
                "threads": threads,
                "lock_configuration": True,
            },
        )

    def close(self) -> None:
        self.con.close()

    def __enter__(self) -> "SQLRunner":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def continue_after(self, last_id: int) -> None:
        """Sigue la numeración después de q{last_id}. Al reanudar un flujo con un runner nuevo,
        las consultas nuevas no deben repetir los ids que ya cita el informe."""
        self._ids = itertools.count(last_id + 1)

    def run(self, sql: str, max_rows: int | None = None) -> QueryResult:
        """`max_rows` permite un límite menor para una consulta (p. ej., lo que ve el LLM)."""
        limit = self.max_rows if max_rows is None else min(max_rows, self.max_rows)
        qid = f"q{next(self._ids)}"
        sql = sql.strip().rstrip(";").strip()
        problem = self.validate(sql)
        if problem:
            return QueryResult(qid, sql, ok=False, error=problem)

        with self._lock:  # una consulta a la vez por conexión
            timed_out = threading.Event()

            def _interrupt() -> None:
                timed_out.set()
                self.con.interrupt()

            timer = threading.Timer(self.timeout_s, _interrupt)
            start = time.perf_counter()
            timer.start()
            try:
                cur = self.con.execute(sql)
                columns = [d[0] for d in cur.description]
                rows = cur.fetchmany(limit + 1)
            except duckdb.Error as e:
                elapsed = time.perf_counter() - start
                msg = (
                    f"La consulta superó el tiempo máximo de {self.timeout_s:g} s. "
                    "Simplificala o filtrá más los datos."
                    if timed_out.is_set()
                    else _clean_error(e)
                )
                return QueryResult(qid, sql, ok=False, error=msg, elapsed_s=elapsed)
            finally:
                timer.cancel()
            elapsed = time.perf_counter() - start

        truncated = len(rows) > limit
        rows = rows[:limit]
        return QueryResult(
            qid, sql, ok=True, columns=columns,
            rows=[[_jsonable(v) for v in r] for r in rows],
            truncated=truncated, elapsed_s=elapsed,
        )

    def validate(self, sql: str) -> str | None:
        """Devuelve un mensaje de error si la consulta no está permitida, o None."""
        if not sql:
            return "La consulta está vacía."
        try:
            statements = self.con.extract_statements(sql)
        except duckdb.Error as e:
            return _clean_error(e)
        if len(statements) != 1:
            return f"Se permite una sola sentencia por consulta (llegaron {len(statements)})."
        if statements[0].type not in _ALLOWED:
            return f"Solo se permiten consultas SELECT (llegó {statements[0].type.name})."
        return None

    def tables(self) -> list[str]:
        return [r[0] for r in self.con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main' ORDER BY 1"
        ).fetchall()]


def _clean_error(e: Exception) -> str:
    """El mensaje de DuckDB es útil para que el LLM corrija ("Did you mean ..."); se acorta."""
    msg = str(e).strip()
    return msg if len(msg) <= 1000 else msg[:1000] + "…"


def _jsonable(v: object) -> object:
    if v is None or isinstance(v, (bool, int, str)):
        return v if not isinstance(v, str) or len(v) <= MAX_CELL_CHARS else v[:MAX_CELL_CHARS] + "…"
    if isinstance(v, float):
        return None if math.isnan(v) or math.isinf(v) else v
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (datetime, date, dtime)):
        return v.isoformat()
    if isinstance(v, timedelta):
        return str(v)
    return _jsonable(str(v))


def fmt_value(v: object) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, float):
        # Sin notación científica ni redondeos agresivos: el LLM va a citar estos números.
        if v != 0 and abs(v) < 1e-4:
            return repr(v)
        return f"{v:.4f}".rstrip("0").rstrip(".")
    return str(v)
