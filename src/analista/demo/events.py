"""Eventos del flujo por agente, para mostrar en la interfaz quién trabaja y con qué modelo.

Es un callback de LangChain: no cambia el grafo. Cada nodo del pipeline es el turno de un
agente (planificar → Planner, analizar → Analyst, ...); dentro de cada turno se registran las
consultas SQL y las llamadas a los modelos con sus tokens.

    {"t": 1.234, "type": "agent_start", "agent": "analyst", "subq": 0, "revision": 0, ...}
    {"t": 2.100, "type": "llm", "agent": "analyst", "model": "openai/gpt-oss-120b", "tokens": 1830}
    {"t": 2.300, "type": "sql", "agent": "analyst", "query_id": "q1", "ok": true, "rows": 12, ...}
    {"t": 4.000, "type": "agent_end", "agent": "critic", "approved": false, "problems": [...]}

`t` son segundos desde que empezó la corrida: con eso los ejemplos precalculados se pueden
reproducir con sus tiempos reales. La lista se lee desde otro hilo mientras se escribe (solo
se agregan elementos al final, así que leerla por índice es seguro).
"""

from __future__ import annotations

import time
from typing import Any, Callable
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler

# Nodo del pipeline → agente.
NODE_AGENT = {
    "planificar": "planner",
    "analizar": "analyst",
    "verificar": "critic",
    "visualizar": "visualizer",
    "reportar": "reporter",
}

# Qué modelos usa cada agente ("grande" = principal, "chico" = tareas mecánicas).
AGENT_ROLES = {
    "planner": ["chico"],
    "analyst": ["grande", "chico"],
    "critic": ["grande", "chico"],
    "visualizer": ["chico"],
    "reporter": ["grande", "chico"],
}


class AgentEvents(BaseCallbackHandler):
    """Junta los eventos de una corrida (y de sus reanudaciones) en `self.events`."""

    def __init__(self, on_event: Callable[[dict], None] | None = None) -> None:
        self.events: list[dict] = []
        self._t0 = time.monotonic()
        self._on_event = on_event
        self._nodes: dict[UUID, str] = {}   # run_id del nodo → agente
        self._sql: dict[UUID, dict] = {}    # run_id de ejecutar_sql → consulta pedida
        self._active: str | None = None

    def emit(self, type_: str, **data: Any) -> dict:
        event = {"t": round(time.monotonic() - self._t0, 3), "type": type_, **data}
        self.events.append(event)
        if self._on_event is not None:
            self._on_event(event)
        return event

    # -- nodos del pipeline (turnos de los agentes) ---------------------------------------

    def on_chain_start(self, serialized, inputs, *, run_id: UUID, **kwargs: Any) -> None:
        name = kwargs.get("name") or ""
        if name in NODE_AGENT:
            agent = NODE_AGENT[name]
            self._nodes[run_id] = agent
            self._active = agent
            self.emit("agent_start", agent=agent, **_start_detail(agent, inputs))
        elif name == "ejecutar_sql" and isinstance(inputs, dict):
            self._sql[run_id] = inputs

    def on_chain_end(self, outputs, *, run_id: UUID, **kwargs: Any) -> None:
        if run_id in self._sql:
            asked = self._sql.pop(run_id)
            self._emit_sql(asked.get("proposito", ""), outputs)
            return
        agent = self._nodes.pop(run_id, None)
        if agent is not None:
            self.emit("agent_end", agent=agent, **_end_detail(agent, outputs))
            if self._active == agent:
                self._active = None
            return
        if isinstance(outputs, list) and outputs and isinstance(outputs[0], dict) and outputs[0].get("preparada"):
            for q in outputs:  # revisión estándar: consultas armadas por el sistema
                self._emit_sql(q.get("proposito", ""), q, prepared=True)

    def on_chain_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        self._sql.pop(run_id, None)
        agent = self._nodes.pop(run_id, None)
        # La pausa para aprobar el plan es una excepción de LangGraph, no un error.
        if agent is not None and type(error).__name__ not in ("GraphInterrupt", "NodeInterrupt"):
            self.emit("agent_error", agent=agent, error=type(error).__name__)

    # -- llamadas a los modelos -------------------------------------------------------------

    def on_llm_end(self, response, **kwargs: Any) -> None:
        for gens in response.generations:
            for g in gens:
                msg = getattr(g, "message", None)
                usage = getattr(msg, "usage_metadata", None) or {}
                meta = getattr(msg, "response_metadata", None) or {}
                tokens = int(usage.get("total_tokens") or usage.get("input_tokens", 0) + usage.get("output_tokens", 0))
                self.emit("llm", agent=self._active, model=meta.get("model_name"), tokens=tokens)

    # -- auxiliares -------------------------------------------------------------------------

    def _emit_sql(self, purpose: str, res: Any, prepared: bool = False) -> None:
        get = res.get if isinstance(res, dict) else lambda k, d=None: getattr(res, k, d)
        self.emit(
            "sql", agent="analyst", query_id=get("query_id"), purpose=purpose, sql=get("sql"),
            ok=bool(get("ok")), rows=len(get("rows") or []), error=get("error"),
            ms=round(float(get("elapsed_s") or 0) * 1000, 1), prepared=prepared,
        )


def _start_detail(agent: str, state: Any) -> dict:
    if not isinstance(state, dict):
        return {}
    if agent == "analyst" and state.get("plan"):
        i = state.get("index", 0)
        return {"subq": i, "total": len(state["plan"]), "question": state["plan"][i],
                "revision": state.get("revision", 0)}
    if agent == "critic" and state.get("current"):
        return {"subq": state.get("index", 0), "question": state["current"].get("question")}
    return {}


def _end_detail(agent: str, update: Any) -> dict:
    if not isinstance(update, dict):
        return {}
    if agent == "planner":
        return {"plan": list(update.get("plan") or []), "fallback": bool(update.get("plan_fallback"))}
    if agent == "analyst":
        cur = update.get("current") or {}
        return {"status": cur.get("status"), "queries": len(cur.get("queries") or [])}
    if agent == "critic":
        attempt = (update.get("attempts") or [{}])[0]
        critic = attempt.get("critic")
        if critic is None:
            return {"approved": None, "layer": "sin_revisar", "problems": []}
        return {"approved": critic.approved, "layer": critic.layer, "problems": list(critic.problems)[:3],
                "retry": bool(update.get("feedback"))}
    if agent == "visualizer":
        return {"charts": len(update.get("charts") or [])}
    if agent == "reporter":
        return {"charts": len(update.get("charts") or [])}
    return {}
