"""Caché de respuestas del LLM en SQLite, para repetir la evaluación sin gastar tokens.

La clave es el prompt completo más la configuración del modelo (nombre, temperatura,
herramientas, formato de respuesta): si cambia un prompt o un parámetro, esa llamada se paga
de nuevo; si no cambió nada, sale de la caché. Con temperatura 0 la evaluación se vuelve
reproducible y gratis después de la primera corrida.

Se implementa sobre la interfaz de caché de LangChain (`set_llm_cache`), así funciona con
cualquier modelo de chat sin tocar los agentes.
"""

from __future__ import annotations

import hashlib
import sqlite3
import threading
import warnings
from pathlib import Path
from typing import Any

from langchain_core.caches import BaseCache
from langchain_core.globals import set_llm_cache
from langchain_core.load import dumps, loads
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, Generation

# Lo único que guarda la caché: generaciones con mensajes del asistente. Deserializar solo
# esas clases evita que un archivo de caché manipulado instancie otra cosa.
_ALLOWED = [ChatGeneration, Generation, AIMessage]


class SQLiteLLMCache(BaseCache):
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._con = sqlite3.connect(str(self.path), check_same_thread=False)
        self._con.execute("CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        self._con.commit()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def _key(prompt: str, llm_string: str) -> str:
        return hashlib.sha256(f"{llm_string}\x00{prompt}".encode()).hexdigest()

    def lookup(self, prompt: str, llm_string: str) -> Any:
        with self._lock:
            row = self._con.execute(
                "SELECT value FROM cache WHERE key = ?", (self._key(prompt, llm_string),)
            ).fetchone()
        if row is None:
            self.misses += 1
            return None
        self.hits += 1
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # `loads` está marcado como beta en langchain_core
            return loads(row[0], allowed_objects=_ALLOWED)

    def update(self, prompt: str, llm_string: str, return_val: Any) -> None:
        with self._lock:
            self._con.execute(
                "INSERT OR REPLACE INTO cache (key, value) VALUES (?, ?)",
                (self._key(prompt, llm_string), dumps(return_val)),
            )
            self._con.commit()

    def clear(self, **kwargs: Any) -> None:
        with self._lock:
            self._con.execute("DELETE FROM cache")
            self._con.commit()

    def close(self) -> None:
        self._con.close()


def enable_cache(path: str | Path) -> SQLiteLLMCache:
    """Activa la caché para todas las llamadas a modelos de chat del proceso."""
    cache = SQLiteLLMCache(path)
    set_llm_cache(cache)
    return cache


def disable_cache() -> None:
    set_llm_cache(None)
