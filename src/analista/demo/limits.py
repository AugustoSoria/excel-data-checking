"""Límites de uso de la demo pública, que responde con la key de Groq del autor.

Dos límites, por día (UTC):
- Por visitante (IP): pocas preguntas por día. Es un límite de cortesía para que una persona
  no se lleve todo el cupo sin querer: la IP se puede falsear (lo advierte la documentación
  de Streamlit) y varias personas pueden compartir una.
- Global, en tokens: la protección real del cupo. Antes de empezar una pregunta se exige un
  margen (`min_tokens_to_start`, lo que gasta una pregunta cara); al terminar se suman los
  tokens que se usaron de verdad. Así la demo deja de aceptar preguntas antes de que Groq
  corte a mitad de un análisis.

Las IP no se guardan: se guarda un hash con sal. El archivo es SQLite (en Streamlit Community
Cloud el disco se borra al reiniciar la app; los contadores vuelven a cero, lo que solo
puede dar algo más de margen ese día).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

DEFAULT_QUESTIONS_PER_IP = 3
DEFAULT_TOKENS_PER_DAY = 250_000      # todos los modelos (principal y respaldos)
DEFAULT_MIN_TOKENS_TO_START = 40_000  # lo que puede gastar una pregunta exploratoria


@dataclass
class Decision:
    allowed: bool
    reason: str | None = None


def _today_utc() -> dt.date:
    return dt.datetime.now(dt.timezone.utc).date()


class UsageLimits:
    def __init__(
        self,
        path: str | Path,
        questions_per_ip: int | None = None,
        tokens_per_day: int | None = None,
        min_tokens_to_start: int | None = None,
        salt: str | None = None,
        today: Callable[[], dt.date] = _today_utc,
    ) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.questions_per_ip = questions_per_ip or int(os.getenv("DEMO_PREGUNTAS_POR_IP", DEFAULT_QUESTIONS_PER_IP))
        self.tokens_per_day = tokens_per_day or int(os.getenv("DEMO_TOKENS_POR_DIA", DEFAULT_TOKENS_PER_DAY))
        self.min_tokens_to_start = min_tokens_to_start or int(
            os.getenv("DEMO_TOKENS_MINIMOS", DEFAULT_MIN_TOKENS_TO_START))
        self._salt = salt if salt is not None else os.getenv("DEMO_SAL_IP", "analista")
        self._today = today
        with self._tx() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS preguntas (dia TEXT, visitante TEXT, n INTEGER, "
                         "PRIMARY KEY (dia, visitante))")
            conn.execute("CREATE TABLE IF NOT EXISTS tokens (dia TEXT PRIMARY KEY, n INTEGER)")

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        """Una transacción con bloqueo de escritura desde el principio (BEGIN IMMEDIATE): lo
        que se lee adentro no cambia hasta el final. Una conexión por operación: Streamlit
        atiende cada sesión en su propio hilo."""
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

    def _visitor(self, ip: str) -> str:
        return hashlib.sha256(f"{self._salt}:{ip}".encode()).hexdigest()[:32]

    def questions_left(self, ip: str) -> int:
        with self._tx() as conn:
            return self._questions_left(conn, ip)

    def tokens_left(self) -> int:
        with self._tx() as conn:
            return self._tokens_left(conn)

    def check(self, ip: str) -> Decision:
        with self._tx() as conn:
            return self._decide(conn, ip)

    def reserve(self, ip: str) -> Decision:
        """Comprueba y descuenta una pregunta en la misma transacción: dos pestañas a la vez
        no pueden pasar las dos con la última pregunta disponible."""
        with self._tx() as conn:
            decision = self._decide(conn, ip)
            if decision.allowed:
                conn.execute("INSERT INTO preguntas VALUES (?, ?, 1) ON CONFLICT (dia, visitante) "
                             "DO UPDATE SET n = n + 1", (self._day(), self._visitor(ip)))
            return decision

    def _decide(self, conn: sqlite3.Connection, ip: str) -> Decision:
        if self._tokens_left(conn) < self.min_tokens_to_start:
            return Decision(False, "La demo llegó a su límite de uso de hoy. Volvé mañana o mirá los "
                                   "ejemplos precalculados.")
        if self._questions_left(conn, ip) <= 0:
            return Decision(False, f"Llegaste al máximo de {self.questions_per_ip} preguntas por día. "
                                   "Volvé mañana o mirá los ejemplos precalculados.")
        return Decision(True)

    def _questions_left(self, conn: sqlite3.Connection, ip: str) -> int:
        row = conn.execute("SELECT n FROM preguntas WHERE dia = ? AND visitante = ?",
                           (self._day(), self._visitor(ip))).fetchone()
        return max(0, self.questions_per_ip - (row[0] if row else 0))

    def _tokens_left(self, conn: sqlite3.Connection) -> int:
        row = conn.execute("SELECT n FROM tokens WHERE dia = ?", (self._day(),)).fetchone()
        return max(0, self.tokens_per_day - (row[0] if row else 0))

    def record_tokens(self, n: int) -> None:
        if n <= 0:
            return
        with self._tx() as conn:
            conn.execute("INSERT INTO tokens VALUES (?, ?) ON CONFLICT (dia) DO UPDATE SET n = n + ?",
                         (self._day(), n, n))

    def _day(self) -> str:
        return self._today().isoformat()


def client_ip(headers: dict | None, remote: str | None) -> str:
    """IP del visitante. Detrás del proxy de Streamlit Community Cloud la IP de la conexión
    puede ser la del proxy (sería la misma para todos), así que se prefiere el primer valor de
    X-Forwarded-For. Ninguna de las dos es confiable para seguridad: ver el docstring del módulo."""
    forwarded = (headers or {}).get("X-Forwarded-For") or (headers or {}).get("x-forwarded-for")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    # Solo un texto es una IP (el AppTest de Streamlit, por ejemplo, devuelve un mock).
    return remote if isinstance(remote, str) and remote else "local"
