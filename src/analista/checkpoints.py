"""Checkpointer de LangGraph en SQLite: el estado del flujo se guarda después de cada nodo.

Para qué:
- Reanudar una pregunta que se cortó a mitad de camino (cupo agotado, corte de red, proceso
  caído) desde el último paso completo, sin volver a pagar los tokens de lo que ya se hizo.
- Pausar el flujo para que una persona apruebe o edite el plan (interrupt) y retomarlo
  después, aunque sea en otro proceso.

El estado se guarda con msgpack. Al leerlo solo se reconstruyen las clases propias de la
lista: un archivo de checkpoints modificado no puede hacer que se instancie otra cosa.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver

# Clases propias que viajan en el estado del flujo.
STATE_TYPES = [
    ("analista.agents.analyst", "Respuesta"),
    ("analista.agents.analyst", "Cifra"),
    ("analista.agents.critic", "CriticResult"),
    ("analista.charts", "ChartSpec"),
]


def open_checkpointer(path: str | Path) -> SqliteSaver:
    """Checkpointer sobre el archivo `path` (se crea si no existe). Cerralo con `.conn.close()`."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    return SqliteSaver(conn, serde=JsonPlusSerializer(allowed_msgpack_modules=STATE_TYPES))
