# Analista de datos multi-agente

Subí un CSV o Excel y hacé preguntas en lenguaje natural; recibí un informe con números,
gráficos y explicación.

> En construcción. Etapa actual: **2 — Analyst con autocorrección de SQL**.

## Instalación y tests

Requiere [uv](https://docs.astral.sh/uv/).

```
uv sync
copy .env.example .env
uv run pytest
```

En `.env` va la API key de Groq (gratis en https://console.groq.com/keys). Los tests no la
necesitan: usan un LLM simulado.

## Diseño

- **Ingesta** ([src/analista/ingest.py](src/analista/ingest.py)): codificación, separador,
  coma decimal, fechas dd/mm, títulos y notas al pie, filas de "Total", códigos con ceros a
  la izquierda. Todo lo que se corrige o descarta queda registrado como advertencia.
- **SQL** ([src/analista/sql_tool.py](src/analista/sql_tool.py)): base DuckDB abierta en solo
  lectura, sin acceso a archivos ni red, con configuración bloqueada, una sola sentencia
  SELECT, timeout y límite de filas. Un SELECT común de DuckDB puede leer archivos del
  servidor (`read_csv('/etc/passwd')`), por eso validar "solo SELECT" no alcanza.
- **Perfil** ([src/analista/profile.py](src/analista/profile.py)): resumen compacto y
  delimitado; el contenido de las celdas se trata como dato, nunca como instrucción.
- **Analyst** ([src/analista/agents/analyst.py](src/analista/agents/analyst.py)): grafo de
  LangGraph en dos fases. Primero el modelo principal consulta con `ejecutar_sql` y responde
  en texto, citando la consulta de cada número (`127.466,35 [q1]`). Si una consulta falla, el
  error de DuckDB vuelve al modelo para que la corrija (máximo 3 reintentos seguidos). Después
  un modelo chico, sin herramientas, extrae las cifras citadas a JSON; el texto de la
  respuesta no lo reescribe ningún LLM. Las dos fases existen porque gpt-oss, con
  herramientas disponibles, marca todo JSON que genera como una llamada a una herramienta
  inexistente y Groq rechaza el pedido. Los límites (reintentos, consultas, llamadas al
  modelo) los controla el grafo, no el LLM.
