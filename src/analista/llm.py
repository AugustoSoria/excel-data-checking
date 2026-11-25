"""Creación de los modelos de lenguaje.

La API key se lee de la variable de entorno GROQ_API_KEY (o de un archivo .env en la raíz
del proyecto). Nunca se escribe en el código ni en los logs.
"""

from __future__ import annotations

import os

from dotenv import load_dotenv
from langchain_core.language_models import BaseChatModel

DEFAULT_MODEL = "openai/gpt-oss-120b"
DEFAULT_SMALL_MODEL = "openai/gpt-oss-20b"  # tareas mecánicas (p. ej. estructurar la respuesta)


class MissingAPIKey(RuntimeError):
    pass


def make_small_llm(api_key: str | None = None) -> BaseChatModel:
    """Modelo chico para tareas mecánicas. En Groq los límites son por modelo, así que no
    consume el cupo del modelo principal."""
    return make_llm(os.getenv("ANALISTA_SMALL_MODEL", DEFAULT_SMALL_MODEL), api_key)


def make_llm(model: str | None = None, api_key: str | None = None) -> BaseChatModel:
    """Modelo principal (Planner, Analyst, Critic).

    `api_key` permite usar la clave de un visitante sin tocar el entorno (demo pública).
    """
    from langchain_groq import ChatGroq

    load_dotenv()
    key = api_key or os.getenv("GROQ_API_KEY")
    if not key:
        raise MissingAPIKey(
            "Falta la API key de Groq: creá un archivo .env con GROQ_API_KEY=... "
            "(se consigue gratis en https://console.groq.com/keys)."
        )
    return ChatGroq(
        model=model or os.getenv("ANALISTA_MODEL", DEFAULT_MODEL),
        api_key=key,
        temperature=0,
        reasoning_effort="low",  # gpt-oss: razonamiento corto, menos tokens por llamada
        # PARCHE: el plan gratis de Groq da 8.000 tokens/min y una pregunta compleja usa más.
        # El cliente espera lo que indica Groq (retry-after) y reintenta. La solución de fondo es
        # gastar menos tokens por pregunta; el fallback a otro modelo llega en la etapa 8.
        max_retries=6,
        request_timeout=60,
    )
