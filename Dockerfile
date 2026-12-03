# Demo pública: la API (FastAPI) sirve también la interfaz compilada. Un solo servicio.
#
#   docker build -t analista .
#   docker run --rm -p 8000:8000 --env-file .env analista
#
# Un solo proceso y un solo worker: las sesiones y las corridas viven en memoria.

# --- 1) Interfaz (React) -------------------------------------------------------
FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# --- 2) API (Python con uv) ----------------------------------------------------
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg \
    MPLCONFIGDIR=/tmp/matplotlib

WORKDIR /app
# Primero las dependencias (capa que se reutiliza mientras no cambie uv.lock).
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src/ src/
COPY ejemplos/ ejemplos/
RUN uv sync --locked --no-dev

COPY --from=web /web/dist web/dist

ENV PATH="/app/.venv/bin:$PATH" \
    DEMO_WEB=/app/web/dist \
    DEMO_EJEMPLOS=/app/ejemplos \
    DEMO_CARPETA=/tmp/analista-demo \
    PORT=8000

RUN useradd --create-home app
USER app

EXPOSE 8000
# --proxy-headers: detrás del proxy del hosting, la IP del visitante llega en X-Forwarded-For.
CMD ["sh", "-c", "exec uvicorn analista.api.server:app --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
