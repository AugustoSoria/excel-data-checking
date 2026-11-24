# Analista de datos multi-agente

Subí un CSV o Excel y hacé preguntas en lenguaje natural; recibí un informe con números,
gráficos y explicación.

> En construcción. Etapa actual: **1 — ingesta, perfil y SQL seguro**.

## Instalación y tests

Requiere [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run pytest
```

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
