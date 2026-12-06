"""Creación de los modelos de lenguaje, con modelos de respaldo.

La API key se lee de la variable de entorno GROQ_API_KEY (o de un archivo .env en la raíz
del proyecto). Nunca se escribe en el código ni en los logs.

Qué pasa cuando Groq falla:
- Límite por minuto (TPM/RPM, 429): conviene esperar. Groq dice cuánto (unos segundos) y
  `_ChatGroq` espera eso y reintenta.
- Límite por día (TPD/RPD, 429), modelo dado de baja (404), error del servidor (5xx),
  timeout o red caída: esperar no sirve. Se pasa enseguida al modelo de respaldo
  (`with_fallbacks`), que en Groq tiene su propio cupo. Antes, un 429 por día se reintentaba
  6 veces (unos 25 s perdidos) y después la pregunta fallaba entera.
- 400 por una generación inválida del modelo (tool_use_failed) y 401 por una key inválida:
  no se manejan acá. El primero lo corrige el Analyst pidiéndole al modelo que reintente; el
  segundo es un error de configuración que otro modelo no arregla.
"""

from __future__ import annotations

import functools
import os
import re
import time
from typing import Any

from dotenv import load_dotenv
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import Runnable

DEFAULT_MODEL = "openai/gpt-oss-120b"
DEFAULT_SMALL_MODEL = "openai/gpt-oss-20b"  # tareas mecánicas (p. ej. estructurar la respuesta)
# Respaldos: otros modelos, cada uno con su propio cupo diario. Primero el de la misma familia
# (gpt-oss), probado con estos prompts y su formato de herramientas; después Qwen, que se
# probó en vivo con modo JSON y llamadas a herramientas. (Los modelos Llama que había antes
# ya no están disponibles en Groq: los nombres se pueden cambiar en .env.)
DEFAULT_FALLBACKS = "openai/gpt-oss-20b,qwen/qwen3.8-27b"
DEFAULT_SMALL_FALLBACKS = "qwen/qwen3.8-27b"

PER_MINUTE_RETRIES = 5   # esperas por el límite por minuto antes de rendirse
MAX_RETRY_WAIT_S = 60.0  # si Groq pide esperar más que esto, no es un límite por minuto


class MissingAPIKey(RuntimeError):
    pass


def make_llm(
    model: str | None = None, api_key: str | None = None, fallbacks: list[str] | None | bool = None,
) -> Runnable:
    """Modelo principal (Planner, Analyst, Critic), con sus respaldos.

    `api_key` permite usar la clave de un visitante sin tocar el entorno (demo pública).
    `fallbacks`: modelos de respaldo en orden; None los toma de ANALISTA_FALLBACK_MODELS;
    False o [] desactiva el respaldo (la evaluación lo desactiva para comparar siempre el
    mismo modelo).
    """
    primary = model or os.getenv("ANALISTA_MODEL", DEFAULT_MODEL)
    if fallbacks is None:
        fallbacks = _env_list("ANALISTA_FALLBACK_MODELS", DEFAULT_FALLBACKS)
    return _with_fallbacks(primary, fallbacks or [], api_key)


def make_small_llm(api_key: str | None = None, fallbacks: list[str] | None | bool = None) -> Runnable:
    """Modelo chico para tareas mecánicas. En Groq los límites son por modelo, así que no
    consume el cupo del modelo principal."""
    if fallbacks is None:
        fallbacks = _env_list("ANALISTA_SMALL_FALLBACK_MODELS", DEFAULT_SMALL_FALLBACKS)
    return _with_fallbacks(os.getenv("ANALISTA_SMALL_MODEL", DEFAULT_SMALL_MODEL), fallbacks or [], api_key)


def model_name(llm: Any) -> str | None:
    """Nombre del modelo principal de un LLM (con o sin respaldos)."""
    return getattr(getattr(llm, "runnable", llm), "model_name", None)


def is_per_day_limit(e: BaseException) -> bool:
    """429 que no se resuelve esperando unos segundos: cupo diario agotado."""
    return getattr(e, "status_code", None) == 429 and bool(re.search(r"per day|\b(TPD|RPD)\b", str(e)))


def is_request_too_large(e: BaseException) -> bool:
    """413 de Groq: un solo pedido supera los tokens por minuto del plan (8.000 en el gratuito
    para gpt-oss-120b). Reintentar no sirve: hay que mandar menos."""
    return getattr(e, "status_code", None) == 413


# ---------------------------------------------------------------------------
# Construcción
# ---------------------------------------------------------------------------

def _with_fallbacks(primary: str, fallbacks: list[str], api_key: str | None) -> Runnable:
    key = _api_key(api_key)
    main = _chat(primary, key)
    others = [_chat(m, key) for m in fallbacks if m != primary]
    if not others:
        return main
    return main.with_fallbacks(others, exceptions_to_handle=_fallback_errors())


def _chat(model: str, key: str) -> BaseChatModel:
    kwargs: dict[str, Any] = {}
    if model.startswith("openai/gpt-oss"):
        kwargs["reasoning_effort"] = "low"  # razonamiento corto, menos tokens por llamada
    return _chat_class()(
        model=model, api_key=key, temperature=0, request_timeout=60,
        # Los reintentos del cliente cubren fallas pasajeras de red. Los 429 los decide
        # `_ChatGroq`: el cliente reintentaba también los límites por día, que no se
        # resuelven esperando.
        max_retries=1,
        **kwargs,
    )


def _fallback_errors() -> tuple[type[BaseException], ...]:
    import groq

    return (groq.RateLimitError, groq.InternalServerError, groq.NotFoundError,
            groq.APITimeoutError, groq.APIConnectionError)


def _api_key(api_key: str | None) -> str:
    load_dotenv()
    key = api_key or os.getenv("GROQ_API_KEY")
    if not key:
        raise MissingAPIKey(
            "Falta la API key de Groq: creá un archivo .env con GROQ_API_KEY=... "
            "(se consigue gratis en https://console.groq.com/keys)."
        )
    return key


def _env_list(var: str, default: str) -> list[str]:
    return [m.strip() for m in os.getenv(var, default).split(",") if m.strip()]


def _retry_after(e: BaseException) -> float | None:
    """Segundos que pide esperar Groq (encabezado retry-after o "try again in 7.5s")."""
    response = getattr(e, "response", None)
    header = response.headers.get("retry-after") if response is not None else None
    try:
        if header is not None:
            return float(header)
    except ValueError:
        pass
    m = re.search(r"try again in (?:(\d+)m)?([\d.]+)s", str(e))
    return (int(m.group(1) or 0) * 60 + float(m.group(2))) if m else None


@functools.cache
def _chat_class():
    # Se crea al usarse: importar langchain_groq es lento y los tests no lo necesitan.
    from langchain_groq import ChatGroq

    # Mismo nombre que la clase original: es el que muestran las trazas.
    class ChatGroq(ChatGroq):  # noqa: F811
        """ChatGroq que espera solo ante el límite por minuto; los demás errores suben (y
        `with_fallbacks` pasa al respaldo)."""

        def _generate(self, *args: Any, **kwargs: Any):
            for attempt in range(PER_MINUTE_RETRIES + 1):
                try:
                    return super()._generate(*args, **kwargs)
                except Exception as e:  # noqa: BLE001 - se re-lanza si no es un límite por minuto
                    wait = _retry_after(e) if getattr(e, "status_code", None) == 429 else None
                    if (wait is None or wait > MAX_RETRY_WAIT_S or is_per_day_limit(e)
                            or attempt == PER_MINUTE_RETRIES):
                        raise
                    time.sleep(wait + 0.5)
            raise AssertionError("inalcanzable")

    return ChatGroq
