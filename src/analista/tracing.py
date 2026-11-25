"""Trazas con Langfuse.

Si hay LANGFUSE_PUBLIC_KEY y LANGFUSE_SECRET_KEY (en el entorno o en .env), cada corrida del
flujo queda registrada como una traza: grafos y nodos, cada llamada al modelo (prompt,
respuesta, tokens, latencia), cada SQL ejecutado y las verificaciones deterministas. Si no hay
keys, no se traza nada y la app funciona igual.

Se integra por el `config` de LangChain (callbacks + metadata), no tocando cada agente: los
nodos, subgrafos y modelos heredan el callback solos. Cambiar a otro proveedor de trazas
(p. ej. LangSmith) es cambiar el callback de este archivo.

Privacidad: la traza incluye datos del usuario (perfil, resultados de consultas). En Langfuse
Cloud salen de la máquina; para la demo pública conviene autohospedar Langfuse o no trazar
las sesiones de los visitantes.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from dotenv import load_dotenv


def is_enabled() -> bool:
    load_dotenv()
    return bool(os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"))


@dataclass
class Tracing:
    config: dict = field(default_factory=dict)  # para graph.invoke / run_pipeline(config=...)
    handler: Any = None

    @property
    def enabled(self) -> bool:
        return self.handler is not None

    def trace_id(self) -> str | None:
        return getattr(self.handler, "last_trace_id", None)

    def trace_url(self) -> str | None:
        if not self.enabled or not self.trace_id():
            return None
        from langfuse import get_client

        return get_client().get_trace_url(trace_id=self.trace_id())

    def flush(self) -> None:
        """Langfuse envía en segundo plano: en scripts cortos hay que vaciar la cola al final."""
        if self.enabled:
            from langfuse import get_client

            get_client().flush()


def start_tracing(
    name: str = "analista",
    session_id: str | None = None,
    user_id: str | None = None,
    tags: list[str] | None = None,
    metadata: dict | None = None,
) -> Tracing:
    """Config para una corrida. `session_id` agrupa varias preguntas sobre el mismo archivo."""
    config: dict[str, Any] = {"run_name": name}
    if not is_enabled():
        return Tracing(config=config)
    from langfuse.langchain import CallbackHandler

    md: dict[str, Any] = dict(metadata or {})
    if session_id:
        md["langfuse_session_id"] = session_id
    if user_id:
        md["langfuse_user_id"] = user_id
    if tags:
        md["langfuse_tags"] = list(tags)
    handler = CallbackHandler()
    return Tracing(config={**config, "callbacks": [handler], "metadata": md}, handler=handler)
