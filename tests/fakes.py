"""LLMs simulados para tests: devuelven respuestas prefijadas y registran cada llamada."""

from __future__ import annotations

import itertools
import json

from langchain_core.messages import AIMessage

_ids = itertools.count()


def sql(query: str, proposito: str = "p", explicacion: str | None = None) -> AIMessage:
    args = {"proposito": proposito, "sql": query}
    if explicacion is not None:
        args["explicacion"] = explicacion
    return AIMessage("", tool_calls=[{"name": "ejecutar_sql", "args": args, "id": f"c{next(_ids)}"}])


def final(text: str) -> AIMessage:
    return AIMessage(text)


def as_json(obj) -> AIMessage:
    return AIMessage(json.dumps(obj, ensure_ascii=False))


def extraction(cifras=(), advertencias=()) -> AIMessage:
    return as_json({"cifras": list(cifras), "advertencias": list(advertencias)})


def cifra(valor, qid: str, desc: str = "d") -> dict:
    return {"valor": valor, "query_id": qid, "descripcion": desc}


class Rejected(Exception):
    """Imita el error 400 de Groq cuando rechaza una generación."""

    def __init__(self):
        super().__init__("tool_use_failed")
        self.body = {"error": {"code": "tool_use_failed",
                               "failed_generation": '{"name": "JSON", "arguments": {}}'}}


class ScriptedLLM:
    """Devuelve respuestas prefijadas (o lanza excepciones) y registra cada llamada."""

    def __init__(self, script=(), name: str = "llm"):
        self.script = list(script)
        self.calls: list[dict] = []
        self.name = name

    def _next(self, messages, tools, **kw):
        self.calls.append({"tools": tools, "messages": messages, **kw})
        if not self.script:
            raise AssertionError(f"El LLM simulado '{self.name}' se quedó sin respuestas")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def invoke(self, messages):
        return self._next(messages, [])

    def bind_tools(self, tools, tool_choice=None, **_):
        return _Bound(self, [t["function"]["name"] for t in tools], {"tool_choice": tool_choice})

    def bind(self, **kwargs):
        return _Bound(self, [], kwargs)


class _Bound:
    def __init__(self, llm, tools, kwargs):
        self.llm, self.tools, self.kwargs = llm, tools, kwargs

    def invoke(self, messages):
        return self.llm._next(messages, self.tools, **self.kwargs)


def chat_model(script, model_name: str = "principal", answered_by: str | None = None):
    """Modelo de chat simulado que es un Runnable de verdad (dispara callbacks, admite
    `with_fallbacks`) e informa en `response_metadata` qué modelo respondió."""
    from langchain_core.language_models import BaseChatModel
    from langchain_core.outputs import ChatGeneration, ChatResult

    class _Chat(BaseChatModel):
        model_name: str
        answered_by: str
        script: list
        calls: list

        @property
        def _llm_type(self) -> str:
            return "scripted"

        def bind_tools(self, tools, **kwargs):
            return self.bind(tools=tools, **kwargs)

        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            self.calls.append({"messages": messages, **kwargs})
            if not self.script:
                raise AssertionError(f"El modelo simulado '{self.model_name}' se quedó sin respuestas")
            item = self.script.pop(0)
            if isinstance(item, Exception):
                raise item
            msg = item.model_copy(update={"response_metadata": {"model_name": self.answered_by}})
            return ChatResult(generations=[ChatGeneration(message=msg)])

    return _Chat(model_name=model_name, answered_by=answered_by or model_name, script=list(script), calls=[])
