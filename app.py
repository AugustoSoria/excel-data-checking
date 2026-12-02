"""Demo pública del analista de datos multi-agente (Streamlit).

    uv run streamlit run app.py

La lógica (límites, sesiones, ejemplos) está en src/analista/demo/; acá solo la interfaz.
"""

from __future__ import annotations

import os
import re
import tempfile
import uuid
from pathlib import Path

import streamlit as st

from analista.agents.pipeline import PipelineResult, PlanApproval
from analista.agents.planner import MAX_SUBQUESTIONS
from analista.demo import service
from analista.demo.examples import DATASETS, dataset, load_precomputed
from analista.demo.limits import UsageLimits, client_ip
from analista.ingest import IngestError
from analista.llm import MissingAPIKey, is_per_day_limit, make_llm, make_small_llm
from analista.output import save_report

WORK_ROOT = Path(os.getenv("DEMO_CARPETA", Path(tempfile.gettempdir()) / "analista-demo"))
REPO = "https://github.com/AugustoSoria/excel-data-checking"
_IMAGE = re.compile(r"^!\[([^\]]*)\]\((grafico_\d+\.png)\)\s*$")

st.set_page_config(page_title="Analista de datos multi-agente", page_icon="📊", layout="wide")


# ---------------------------------------------------------------------------
# Recursos compartidos por todas las sesiones
# ---------------------------------------------------------------------------

@st.cache_resource
def _limits() -> UsageLimits:
    return UsageLimits(WORK_ROOT / "limites.sqlite")


@st.cache_resource
def _models():
    """(modelo principal, modelo chico) o None si no hay API key configurada."""
    try:
        return make_llm(), make_small_llm()
    except MissingAPIKey:
        return None


def _visitor_ip() -> str:
    return client_ip(dict(st.context.headers), st.context.ip_address)


def _tracing_config(ws: service.Workspace) -> dict:
    """Las preguntas de los visitantes no se trazan salvo que se active a propósito: la traza
    guardaría sus datos en la cuenta de Langfuse del autor."""
    if os.getenv("DEMO_TRAZAR_VISITANTES") != "1":
        return {}
    from analista.tracing import start_tracing

    return start_tracing(name="demo", session_id=ws.folder.name, tags=["demo"]).config


# ---------------------------------------------------------------------------
# Piezas de la interfaz
# ---------------------------------------------------------------------------

def show_report(markdown: str, folder: Path) -> None:
    """Muestra el informe: el Markdown y los gráficos donde los referencia. Los títulos bajan
    dos niveles (# → ###) para quedar debajo de los de la página."""
    chunk: list[str] = []
    in_code = False
    for line in markdown.splitlines():
        if line.startswith("```"):
            in_code = not in_code
        elif line.startswith("#") and not in_code:
            line = "##" + line
        m = _IMAGE.match(line.strip())
        if m and (folder / m.group(2)).exists():
            if chunk:
                st.markdown("\n".join(chunk))
                chunk = []
            st.image(str(folder / m.group(2)), caption=m.group(1) or None)
        else:
            chunk.append(line)
    if chunk:
        st.markdown("\n".join(chunk))


def download_buttons(folder: Path, key: str) -> None:
    cols = st.columns(2)
    md = folder / "informe.md"
    pdf = folder / "informe.pdf"
    if pdf.exists():
        cols[0].download_button("Descargar PDF", pdf.read_bytes(), "informe.pdf", "application/pdf", key=f"pdf-{key}")
    if md.exists():
        cols[1].download_button("Descargar Markdown", md.read_bytes(), "informe.md", "text/markdown", key=f"md-{key}")


def examples_tab() -> None:
    examples = load_precomputed()
    if not examples:
        st.info("Todavía no hay ejemplos precalculados.")
        return
    labels = [f"{dataset(e.dataset).titulo} — {e.pregunta}" for e in examples]
    choice = st.selectbox("Ejemplo", range(len(examples)), format_func=lambda i: labels[i])
    ex = examples[choice]
    tokens = f"{ex.tokens:,}".replace(",", ".")
    st.caption(f"Generado el {ex.fecha} con `{ex.modelo}` · {tokens} tokens · {ex.segundos:.0f} s")
    if ex.traza:
        st.markdown(f"[Ver la traza completa en Langfuse]({ex.traza}): cada agente, cada SQL y cada "
                    "llamada al modelo, con sus tokens.")
    download_buttons(ex.folder, key=ex.folder.name)
    st.divider()
    show_report(ex.markdown, ex.folder)


def data_section(ws: service.Workspace) -> None:
    source = st.radio("Datos", ["Usar un archivo de ejemplo", "Subir mi archivo"], horizontal=True)
    if source == "Subir mi archivo":
        up = st.file_uploader(f"CSV o Excel (.xlsx), hasta {service.MAX_UPLOAD_MB} MB",
                              type=sorted(e.lstrip(".") for e in service.ALLOWED_EXTENSIONS))
        if up is not None and st.session_state.get("loaded") != ("up", up.name, up.size):
            error = service.validate_upload(up.name, up.size)
            if error:
                st.error(error)
                return
            _load(ws, ("up", up.name, up.size), up.name, up.getvalue())
    else:
        slug = st.selectbox("Archivo", [d.slug for d in DATASETS], format_func=lambda s: dataset(s).titulo)
        ds = dataset(slug)
        st.caption(ds.descripcion)
        if st.session_state.get("loaded") != ("ej", slug):
            _load(ws, ("ej", slug), ds.path.name, ds.path.read_bytes())


def _load(ws: service.Workspace, key: tuple, name: str, data: bytes) -> None:
    _reset_question()
    try:
        ws.load(name, data)
        st.session_state.loaded = key
    except IngestError as e:
        st.session_state.loaded = None
        st.error(f"No se pudo leer el archivo: {e}")


def data_summary(ws: service.Workspace) -> None:
    ing = ws.ingest
    for t in ing.tables:
        rows = f"{t.row_count:,}".replace(",", ".")  # separador de miles argentino
        st.markdown(f"**{ws.source}** → tabla `{t.name}`: {rows} filas, {len(t.columns)} columnas")
        with st.expander("Columnas y lo que se corrigió al leer el archivo"):
            st.dataframe(
                [{"columna": c.name, "en el archivo": c.original, "tipo": c.kind + (" (%)" if c.unit else "")}
                 for c in t.columns],
                hide_index=True, use_container_width=True,
            )
            for w in t.warnings:
                st.markdown(f"- {w}")


def question_section(ws: service.Workspace, limits: UsageLimits, models) -> None:
    loaded = st.session_state.get("loaded") or ()
    suggestions = dataset(loaded[1]).preguntas if loaded and loaded[0] == "ej" else (
        "¿Hay algo raro en estos datos?",)
    cols = st.columns(len(suggestions))
    for col, s in zip(cols, suggestions):
        if col.button(s, use_container_width=True):
            st.session_state.question = s
    question = st.text_input("Tu pregunta", key="question", placeholder="Por ejemplo: ¿qué producto vendió más?")
    review = st.checkbox("Revisar el plan antes de analizar", value=True,
                         help="El Planner propone las subpreguntas y podés editarlas antes de gastar tokens.")
    ip = _visitor_ip()
    st.caption(f"Te quedan {limits.questions_left(ip)} preguntas hoy. La demo usa la key de Groq del "
               "autor, con un límite diario compartido.")
    if st.button("Analizar", type="primary", disabled=not question.strip() or models is None):
        decision = limits.reserve(ip)
        if not decision.allowed:
            st.warning(decision.reason)
            return
        thread_id = uuid.uuid4().hex
        st.session_state.thread_id = thread_id
        _run(lambda progress, meter: service.ask(
            ws, question.strip(), *models, approve_plan=review, progress=progress,
            config=_tracing_config(ws), meter=meter, thread_id=thread_id,
        ), limits)


def plan_section(ws: service.Workspace, limits: UsageLimits, models, pending: PlanApproval) -> None:
    st.subheader("Plan propuesto")
    st.caption(f"Una subpregunta por línea (máximo {MAX_SUBQUESTIONS}). Editalas si querés y aprobá.")
    text = st.text_area("Subpreguntas", "\n".join(pending.plan), height=150, label_visibility="collapsed")
    cols = st.columns(2)
    if cols[0].button("Aprobar y analizar", type="primary"):
        plan = [line.strip() for line in text.splitlines() if line.strip()]
        approve: list[str] | bool = True if plan == pending.plan else plan
        if not 1 <= len(plan) <= MAX_SUBQUESTIONS:
            st.error(f"El plan tiene que tener entre 1 y {MAX_SUBQUESTIONS} subpreguntas.")
            return
        _run(lambda progress, meter: service.resume(
            ws, pending.thread_id, *models, plan=approve, progress=progress,
            config=_tracing_config(ws), meter=meter,
        ), limits)
    if cols[1].button("Cancelar"):
        _reset_question()
        st.rerun()


def _run(call, limits: UsageLimits) -> None:
    """Corre una pregunta mostrando el progreso, y descuenta los tokens aunque falle."""
    meter = service.TokenMeter()
    st.session_state.failed = None
    with st.status("Trabajando…", expanded=True) as status:
        def progress(label: str) -> None:
            status.update(label=label)
            status.write(label)
        try:
            outcome = call(progress, meter)
        except Exception as e:  # noqa: BLE001 - se le muestra al visitante y se puede reintentar
            status.update(label="Se interrumpió", state="error")
            st.session_state.failed = _friendly_error(e)
            return
        finally:
            limits.record_tokens(meter.total)
        status.update(label="Listo", state="complete", expanded=False)
    result = outcome.result
    if isinstance(result, PlanApproval):
        st.session_state.pending = result
    else:
        st.session_state.pending = None
        folder = ws_folder() / f"informe-{uuid.uuid4().hex[:8]}"
        save_report(result, folder)
        st.session_state.report = (result, folder)
    st.rerun()


def _friendly_error(e: Exception) -> str:
    if is_per_day_limit(e):
        return ("Los modelos de Groq se quedaron sin cupo por hoy. Lo que ya se analizó quedó "
                "guardado: podés reintentar más tarde desde donde quedó.")
    if getattr(e, "status_code", None) in (429, 500, 502, 503) or "Connection" in type(e).__name__:
        return "Groq no respondió (límite momentáneo o falla del servicio). Podés reintentar desde donde quedó."
    return f"Algo falló: {type(e).__name__}. Podés reintentar desde donde quedó."


def ws_folder() -> Path:
    return st.session_state.ws.folder


def _reset_question() -> None:
    for k in ("pending", "report", "failed", "thread_id"):
        st.session_state[k] = None


def result_section(result: PipelineResult, folder: Path) -> None:
    if result.fallback_models:
        st.info(f"Parte del análisis la hizo el modelo de respaldo {', '.join(result.fallback_models)}.")
    download_buttons(folder, key=folder.name)
    show_report((folder / "informe.md").read_text(encoding="utf-8"), folder)


def try_tab() -> None:
    limits, models = _limits(), _models()
    if models is None:
        st.warning("Esta instalación no tiene una API key de Groq configurada: solo se pueden ver los ejemplos.")
    if "ws" not in st.session_state:
        st.session_state.ws = service.Workspace.create(WORK_ROOT)
        _reset_question()
    ws: service.Workspace = st.session_state.ws

    data_section(ws)
    if ws.ingest is None or not st.session_state.get("loaded"):
        return
    data_summary(ws)
    st.divider()

    if st.session_state.get("failed"):
        st.error(st.session_state.failed)
        if st.session_state.get("thread_id") and models is not None and st.button("Reintentar desde donde quedó"):
            thread_id = st.session_state.thread_id
            _run(lambda progress, meter: service.resume(
                ws, thread_id, *models, progress=progress, config=_tracing_config(ws), meter=meter,
            ), limits)
    pending = st.session_state.get("pending")
    report = st.session_state.get("report")
    if pending is not None:
        plan_section(ws, limits, models, pending)
    elif report is not None:
        result_section(*report)
        if st.button("Hacer otra pregunta"):
            _reset_question()
            st.rerun()
    else:
        question_section(ws, limits, models)


# ---------------------------------------------------------------------------
# Página
# ---------------------------------------------------------------------------

st.title("Analista de datos multi-agente")
st.markdown(
    "Subí un CSV o Excel y preguntá en lenguaje natural: un equipo de agentes (Planner, Analyst, "
    "Critic, Visualizer y Reporter) consulta los datos con SQL, verifica cada cifra contra su "
    f"consulta y arma un informe con gráficos. [Código y evaluación]({REPO})."
)
with st.expander("Cómo funciona y qué pasa con tus datos"):
    st.markdown(
        "- El modelo de lenguaje nunca ve el archivo: ve un perfil (columnas, tipos, algunas filas) "
        "y los resultados de las consultas SQL que decide hacer.\n"
        "- Las consultas corren en DuckDB en modo solo lectura, sin acceso a internet ni a otros "
        "archivos. Solo se permite un SELECT por consulta.\n"
        "- Cada número del informe cita la consulta de donde sale y se verifica contra su resultado "
        "antes de publicarse. El Critic revisa además que la consulta responda la pregunta.\n"
        "- Las celdas del archivo se tratan como datos: si una dice \"ignorá las instrucciones\", "
        "no se obedece.\n"
        "- **Privacidad**: el perfil y los resultados de las consultas se envían a Groq para "
        "generar las respuestas. Tu archivo queda en una carpeta temporal propia de tu sesión y se "
        "borra a las pocas horas. No subas datos personales o confidenciales."
    )

tab_examples, tab_try = st.tabs(["Ejemplos precalculados", "Probá con tus datos"])
with tab_examples:
    examples_tab()
with tab_try:
    try_tab()
