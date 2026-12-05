"""API de la demo pública (FastAPI). La interfaz es la app de React de web/.

    uv run uvicorn analista.api.server:app --reload      (API en :8000)
    cd web && npm run dev                                (interfaz en :5173, con proxy a /api)

Con la interfaz compilada (`npm run build`), esta misma app sirve web/dist en "/": en
producción es un solo servicio.

Flujo de una pregunta:
    POST /api/sesiones                       → id de sesión (carpeta de trabajo propia)
    POST /api/sesiones/{id}/datos            → subir un archivo o elegir un ejemplo
    POST /api/sesiones/{id}/preguntas        → empieza la corrida en un hilo; devuelve su id
    GET  /api/corridas/{id}/eventos?desde=n  → eventos por agente (SSE) hasta una pausa o el final
    POST /api/corridas/{id}/plan             → aprobar o editar el plan; los eventos siguen
    POST /api/corridas/{id}/reintentar       → retomar desde donde quedó tras un error

La lógica (límites, sesiones, ejemplos) está en analista.demo; acá solo HTTP.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from ..agents.pipeline import PipelineResult, PlanApproval
from ..agents.planner import MAX_SUBQUESTIONS
from ..demo import service
from ..demo.events import AGENT_ROLES, AgentEvents
from ..demo.examples import DATASETS, PRECOMPUTED, dataset, load_precomputed
from ..demo.limits import UsageLimits, client_ip
from ..ingest import IngestError
from ..llm import MissingAPIKey, is_per_day_limit, model_name
from ..output import save_report

WORK_ROOT = Path(os.getenv("DEMO_CARPETA", Path(tempfile.gettempdir()) / "analista-demo"))
WEB_DIST = Path(os.getenv("DEMO_WEB", Path(__file__).resolve().parents[3] / "web" / "dist"))
REPO = "https://github.com/AugustoSoria/excel-data-checking"
_FILE = re.compile(r"^[\w.-]+\.(png|pdf|md)$")

app = FastAPI(title="Analista de datos multi-agente", docs_url="/api/docs", openapi_url="/api/openapi.json")


class UploadSizeLimit:
    """Corta las subidas grandes antes de leerlas: sin esto, Starlette guarda el cuerpo entero
    (en memoria o en un temporal) antes de que la ruta pueda mirar el tamaño. Se exige
    Content-Length, que los navegadores siempre mandan con un formulario."""

    MARGIN = 64 * 1024  # los encabezados del multipart

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http" and scope["method"] == "POST" and scope["path"].endswith("/datos"):
            length = dict(scope["headers"]).get(b"content-length")
            limit = service.MAX_UPLOAD_MB * 1024 * 1024 + self.MARGIN
            if length is None or not length.isdigit() or int(length) > limit:
                from fastapi.responses import JSONResponse

                status, detail = ((411, "Falta el tamaño del archivo (Content-Length).") if length is None
                                  else (413, f"El archivo supera el máximo de {service.MAX_UPLOAD_MB} MB de la demo."))
                await JSONResponse({"detail": detail}, status_code=status)(scope, receive, send)
                return
        await self.app(scope, receive, send)


app.add_middleware(UploadSizeLimit)


# ---------------------------------------------------------------------------
# Recursos compartidos
# ---------------------------------------------------------------------------

_lock = threading.Lock()
_shared: dict[str, Any] = {}


def limits() -> UsageLimits:
    with _lock:
        if "limits" not in _shared:
            _shared["limits"] = UsageLimits(WORK_ROOT / "limites.sqlite")
        return _shared["limits"]


def models():
    """(modelo principal, modelo chico) o None si no hay API key configurada."""
    from .. import llm  # se lee en cada llamada: los tests reemplazan las fábricas

    with _lock:
        if "models" not in _shared:
            try:
                _shared["models"] = (llm.make_llm(), llm.make_small_llm())
            except MissingAPIKey:
                _shared["models"] = None
        return _shared["models"]


def reset_shared() -> None:
    """Para los tests: olvida límites, modelos y sesiones."""
    with _lock:
        _shared.clear()
    _sessions.clear()
    _runs.clear()


def _model_names() -> dict[str, str | None] | None:
    m = models()
    if m is None:
        return None
    return {"grande": model_name(m[0]), "chico": model_name(m[1])}


def _tracing_config(ws: service.Workspace) -> dict:
    """Las preguntas de los visitantes no se trazan salvo que se active a propósito: la traza
    guardaría sus datos en la cuenta de Langfuse del autor."""
    if os.getenv("DEMO_TRAZAR_VISITANTES") != "1":
        return {}
    from ..tracing import start_tracing

    return start_tracing(name="demo", session_id=ws.folder.name, tags=["demo"]).config


# ---------------------------------------------------------------------------
# Sesiones y corridas (en memoria: la demo corre en un solo proceso)
# ---------------------------------------------------------------------------

@dataclass
class Session:
    id: str
    ws: service.Workspace
    loaded: tuple | None = None  # ("ej", slug) o ("up", nombre)


@dataclass
class Run:
    id: str
    session: Session
    question: str
    thread_id: str
    events: AgentEvents = field(default_factory=AgentEvents)
    status: str = "corriendo"  # corriendo | plan | listo | error
    worker: threading.Thread | None = None
    started: float = field(default_factory=time.monotonic)
    tokens: int = 0
    folder: Path | None = None


_sessions: dict[str, Session] = {}
_runs: dict[str, Run] = {}


def _session(sid: str) -> Session:
    s = _sessions.get(sid)
    if s is None or not s.ws.folder.exists():
        raise HTTPException(404, "La sesión venció. Recargá la página para empezar otra.")
    return s


def _run(rid: str) -> Run:
    r = _runs.get(rid)
    if r is None:
        raise HTTPException(404, "No existe esa corrida (puede haberse reiniciado el servidor).")
    return r


def _ip(request: Request) -> str:
    return client_ip(dict(request.headers), request.client.host if request.client else None)


# ---------------------------------------------------------------------------
# Información general y ejemplos
# ---------------------------------------------------------------------------

@app.get("/api/info")
def info(request: Request) -> dict:
    lim = limits()
    return {
        "repo": REPO,
        "modelos": _model_names(),
        "roles": AGENT_ROLES,
        "max_mb": service.MAX_UPLOAD_MB,
        "extensiones": sorted(service.ALLOWED_EXTENSIONS),
        "max_subpreguntas": MAX_SUBQUESTIONS,
        "preguntas_restantes": lim.questions_left(_ip(request)),
        "datasets": [{"slug": d.slug, "titulo": d.titulo, "descripcion": d.descripcion,
                      "preguntas": list(d.preguntas)} for d in DATASETS],
    }


@app.get("/api/ejemplos")
def examples() -> list[dict]:
    out = []
    for ex in load_precomputed():
        ds = next((d for d in DATASETS if d.slug == ex.dataset), None)
        out.append({
            "id": ex.folder.name, "dataset": ex.dataset, "titulo": ds.titulo if ds else ex.dataset,
            "pregunta": ex.pregunta, "fecha": ex.fecha, "modelo": ex.modelo, "tokens": ex.tokens,
            "segundos": ex.segundos, "traza": ex.traza, "eventos": (ex.folder / "eventos.json").exists(),
        })
    return out


@app.get("/api/ejemplos/{eid}")
def example(eid: str) -> dict:
    ex = next((e for e in load_precomputed() if e.folder.name == eid), None)
    if ex is None:
        raise HTTPException(404, "No existe ese ejemplo.")
    events_path = ex.folder / "eventos.json"
    events = json.loads(events_path.read_text(encoding="utf-8")) if events_path.exists() else None
    return {"markdown": ex.markdown, "eventos": events, "pdf": ex.pdf is not None,
            "archivos": f"/api/ejemplos/{eid}/archivos"}


@app.get("/api/ejemplos/{eid}/archivos/{name}")
def example_file(eid: str, name: str) -> FileResponse:
    if not _FILE.match(name) or not re.fullmatch(r"[\w-]+", eid):
        raise HTTPException(404)
    return _file(PRECOMPUTED / eid / name)


def _file(path: Path) -> FileResponse:
    if not path.is_file():
        raise HTTPException(404, "No existe ese archivo.")
    return FileResponse(path, filename=path.name if path.suffix in (".pdf", ".md") else None)


# ---------------------------------------------------------------------------
# Sesión: datos
# ---------------------------------------------------------------------------

@app.post("/api/sesiones")
def new_session() -> dict:
    ws = service.Workspace.create(WORK_ROOT)
    sid = secrets.token_urlsafe(16)
    _sessions[sid] = Session(sid, ws)
    return {"id": sid}


@app.post("/api/sesiones/{sid}/datos")
async def load_data(sid: str, archivo: UploadFile | None = File(None), ejemplo: str | None = Form(None)) -> dict:
    s = _session(sid)
    if archivo is not None:
        name = archivo.filename or "datos.csv"
        # El tamaño se mira antes de leer: un archivo enorme no llega a cargarse en memoria.
        error = service.validate_upload(name, archivo.size or 0)
        if error:
            raise HTTPException(400, error)
        data = await archivo.read()
        error = service.validate_upload(name, len(data), data)
        if error:
            raise HTTPException(400, error)
        key: tuple = ("up", name)
    elif ejemplo:
        try:
            ds = dataset(ejemplo)
        except StopIteration:
            raise HTTPException(404, "No existe ese archivo de ejemplo.") from None
        name, data, key = ds.path.name, ds.path.read_bytes(), ("ej", ds.slug)
    else:
        raise HTTPException(400, "Mandá un archivo o el nombre de un ejemplo.")
    try:
        ing = await asyncio.to_thread(s.ws.load, name, data)
    except IngestError as e:
        s.loaded = None
        raise HTTPException(400, f"No se pudo leer el archivo: {e}") from None
    s.loaded = key
    suggestions = list(dataset(key[1]).preguntas) if key[0] == "ej" else ["¿Hay algo raro en estos datos?"]
    return {
        "archivo": name,
        "tablas": [{
            "nombre": t.name, "filas": t.row_count,
            "columnas": [{"nombre": c.name, "original": c.original, "tipo": c.kind, "unidad": c.unit}
                         for c in t.columns],
            "avisos": list(t.warnings),
        } for t in ing.tables],
        "sugerencias": suggestions,
    }


@app.get("/api/sesiones/{sid}/tablas/{tabla}")
def table_rows(sid: str, tabla: str, desde: int = 0, orden: str | None = None, desc: bool = False,
               buscar: str = "") -> dict:
    """Visor de datos: una página de la tabla tal como la consultan los agentes."""
    s = _session(sid)
    if s.ws.ingest is None:
        raise HTTPException(404, "Todavía no hay datos cargados.")
    try:
        return service.table_page(s.ws, tabla, offset=desde, order=orden, desc=desc, search=buscar[:200])
    except KeyError:
        raise HTTPException(404, "No existe esa tabla o columna.") from None


@app.get("/api/sesiones/{sid}/original")
def original_file(sid: str) -> FileResponse:
    """El archivo tal como se subió (o el de prueba), con su nombre."""
    s = _session(sid)
    path = s.ws.source_file
    if path is None or not path.is_file():
        raise HTTPException(404, "Todavía no hay datos cargados.")
    return FileResponse(path, filename=s.ws.source or path.name)


# ---------------------------------------------------------------------------
# Corridas
# ---------------------------------------------------------------------------

class Question(BaseModel):
    pregunta: str
    revisar_plan: bool = True


class PlanDecision(BaseModel):
    plan: list[str] | None = None  # None = aprobado tal cual


@app.post("/api/sesiones/{sid}/preguntas")
def ask(sid: str, body: Question, request: Request) -> dict:
    s = _session(sid)
    question = body.pregunta.strip()
    if not question:
        raise HTTPException(400, "Escribí una pregunta.")
    if s.ws.ingest is None or s.loaded is None:
        raise HTTPException(400, "Primero cargá un archivo.")
    m = models()
    if m is None:
        raise HTTPException(503, "Esta instalación no tiene una API key de Groq: solo se pueden ver los ejemplos.")
    decision = limits().reserve(_ip(request))
    if not decision.allowed:
        raise HTTPException(429, decision.reason)
    run = Run(id=uuid.uuid4().hex, session=s, question=question, thread_id=uuid.uuid4().hex)
    _runs[run.id] = run
    _start(run, lambda meter: service.ask(
        s.ws, question, *m, approve_plan=body.revisar_plan, config=_config(run), meter=meter,
        thread_id=run.thread_id,
    ))
    return {"id": run.id}


@app.post("/api/corridas/{rid}/plan")
def approve(rid: str, body: PlanDecision) -> dict:
    run = _run(rid)
    if run.status != "plan":
        raise HTTPException(409, "Esta corrida no está esperando la aprobación del plan.")
    plan: list[str] | bool = True
    if body.plan is not None:
        plan = [p.strip() for p in body.plan if p.strip()]
        if not 1 <= len(plan) <= MAX_SUBQUESTIONS:
            raise HTTPException(400, f"El plan tiene que tener entre 1 y {MAX_SUBQUESTIONS} subpreguntas.")
    m = models()
    _start(run, lambda meter: service.resume(
        run.session.ws, run.thread_id, *m, plan=plan, config=_config(run), meter=meter))
    return {"ok": True}


@app.post("/api/corridas/{rid}/reintentar")
def retry(rid: str) -> dict:
    run = _run(rid)
    if run.status != "error":
        raise HTTPException(409, "Esta corrida no terminó con un error.")
    m = models()
    _start(run, lambda meter: service.resume(
        run.session.ws, run.thread_id, *m, config=_config(run), meter=meter))
    return {"ok": True}


def _config(run: Run) -> dict:
    cfg = _tracing_config(run.session.ws)
    return {**cfg, "callbacks": [*(cfg.get("callbacks") or []), run.events]}


def _start(run: Run, call) -> None:
    if run.worker is not None and run.worker.is_alive():
        raise HTTPException(409, "La corrida ya está en marcha.")
    run.status = "corriendo"
    run.worker = threading.Thread(target=_work, args=(run, call), daemon=True)
    run.worker.start()


def _work(run: Run, call) -> None:
    """Corre en un hilo: el resultado (plan, informe o error) se publica como un evento más."""
    meter = service.TokenMeter()
    try:
        outcome = call(meter)
    except Exception as e:  # noqa: BLE001 - se le muestra al visitante y se puede reintentar
        run.status = "error"
        run.events.emit("error", message=_friendly_error(e))
        return
    finally:
        run.tokens += meter.total
        limits().record_tokens(meter.total)
    result = outcome.result
    if isinstance(result, PlanApproval):
        run.status = "plan"
        run.events.emit("plan", question=result.question, plan=result.plan)
        return
    folder = run.session.ws.folder / f"informe-{run.id[:8]}"
    saved = save_report(result, folder)
    run.folder = folder
    run.status = "listo"
    run.events.emit("report", **_report_payload(result, saved.pdf is not None, run))


def _report_payload(result: PipelineResult, pdf: bool, run: Run) -> dict:
    return {
        "markdown": (run.folder / "informe.md").read_text(encoding="utf-8"),
        "archivos": f"/api/corridas/{run.id}/archivos",
        "pdf": pdf,
        "tokens": run.tokens,
        "segundos": round(time.monotonic() - run.started, 1),
        "respaldos": result.fallback_models,
    }


def _friendly_error(e: Exception) -> str:
    if is_per_day_limit(e):
        return ("Los modelos de Groq se quedaron sin cupo por hoy. Lo que ya se analizó quedó "
                "guardado: podés reintentar más tarde desde donde quedó.")
    if getattr(e, "status_code", None) in (429, 500, 502, 503) or "Connection" in type(e).__name__:
        return "Groq no respondió (límite momentáneo o falla del servicio). Podés reintentar desde donde quedó."
    return f"Algo falló: {type(e).__name__}. Podés reintentar desde donde quedó."


@app.get("/api/corridas/{rid}/eventos")
async def events(rid: str, request: Request, desde: int = 0) -> StreamingResponse:
    """Eventos de la corrida como Server-Sent Events, desde el índice `desde`. El flujo se
    cierra en una pausa (plan), al terminar o ante un error; para seguir después de aprobar el
    plan, se vuelve a abrir con `desde` = eventos ya recibidos. Si el navegador se reconecta
    solo, manda Last-Event-ID y se sigue desde ahí (sin repetir eventos)."""
    run = _run(rid)
    last = request.headers.get("last-event-id", "")
    start = int(last) if last.isdigit() else desde

    async def stream():
        i = max(0, start)
        idle = 0.0
        while True:
            evs = run.events.events
            while i < len(evs):
                yield f"id: {i + 1}\ndata: {json.dumps(evs[i], ensure_ascii=False, default=str)}\n\n"
                i += 1
                idle = 0.0
            working = run.worker is not None and run.worker.is_alive()
            if not working and i >= len(run.events.events):
                yield "event: fin\ndata: {}\n\n"
                return
            await asyncio.sleep(0.15)
            idle += 0.15
            if idle >= 15:  # mantiene viva la conexión detrás de proxies
                idle = 0.0
                yield ": sigue\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/corridas/{rid}/archivos/{name}")
def run_file(rid: str, name: str) -> FileResponse:
    run = _run(rid)
    if run.folder is None or not _FILE.match(name):
        raise HTTPException(404)
    return _file(run.folder / name)


# ---------------------------------------------------------------------------
# Interfaz compilada
# ---------------------------------------------------------------------------

if WEB_DIST.is_dir():
    app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
