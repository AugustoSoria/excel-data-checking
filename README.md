# Analista de datos multi-agente

Subí un CSV o Excel y hacé preguntas en lenguaje natural; recibí un informe con números,
gráficos y explicación.

> En construcción. Etapa actual: **7 — Evaluación**.

## Instalación y tests

Requiere [uv](https://docs.astral.sh/uv/).

```
uv sync
copy .env.example .env
uv run pytest
uv run python -m analista.evaluation
```

En `.env` va la API key de Groq (gratis en https://console.groq.com/keys). Los tests no la
necesitan: usan un LLM simulado.

## Resultados de la evaluación

Corrida del 30/11/2026, sin caché, con `openai/gpt-oss-120b` (modelo principal) y
`openai/gpt-oss-20b` (modelo chico), sobre el dataset sintético de 353 ventas. Se compara el
sistema multi-agente con un solo agente (el Analyst con las mismas herramientas).

| Sistema | Aciertos | Numéricas | Categorías | Anomalías (recall) | Sin respuesta | Tokens/pregunta | Segundos/pregunta |
|---|---|---|---|---|---|---|---|
| Multi-agente | 9/9 | 4/4 | 3/3 | 100 % | 1/1 | 12.169 | 59 |
| Un solo agente | 8/9 | 4/4 | 3/3 | 50 % | 1/1 | 5.251 | 20 |

- **Critic con errores plantados:** detectó 3 de 3 respuestas con errores (porcentaje tratado
  como monto, suma en lugar de promedio, período sin filtrar) y no rechazó ninguna de las 3
  correctas.
- **La diferencia está en la pregunta exploratoria.** En las preguntas concretas los dos
  sistemas aciertan todo; con 9 casos, eso no permite afirmar que uno sea más preciso que el
  otro. En "¿hay algo raro en estos datos?", el multi-agente encuentra las 4 anomalías
  plantadas gracias a la revisión estándar; el agente único, 2.
- **Costo:** el multi-agente gasta 2,3 veces más tokens y tarda 3 veces más. La pregunta
  exploratoria sola consume 37.500 tokens del modelo grande (4 subpreguntas, cada una con su
  respuesta y su verificación).
- **Recuperación de errores de SQL:** en esta corrida no hubo errores de SQL. En corridas
  anteriores el Analyst se recuperó de los que tuvo; además, los tests la cubren con un LLM
  simulado.
- **Limitación conocida:** la verificación determinista comprueba los números, no las
  afirmaciones en texto. Como las respuestas de la revisión estándar no pasan por el Critic
  con LLM, una advertencia sin respaldo puede llegar al informe. En esta corrida pasó una:
  "también aparecen valores nulos en otras columnas", cuando solo `sucursal` tiene nulos.

El detalle por caso y las trayectorias quedan en `evals/resultados/` al correr la
evaluación.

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
- **Flujo completo** ([src/analista/agents/pipeline.py](src/analista/agents/pipeline.py)):
  Planner → Analyst ⇄ Critic → Reporter. Las subpreguntas se procesan en secuencia (en
  paralelo chocarían con el límite de tokens por minuto de Groq).
- **Planner** ([planner.py](src/analista/agents/planner.py)): modelo chico; divide la pregunta
  en 1 a 4 subpreguntas. Si falla, usa la pregunta original. Las preguntas exploratorias
  ("¿hay algo raro?") solo las reconoce: el plan es la **revisión estándar**
  ([review.py](src/analista/agents/review.py)), con consultas armadas a partir de las columnas
  (filas duplicadas, nulos, negativos y valores extremos con la regla de Tukey a 3·IQR) que
  se ejecutan antes del Analyst. Cuando el LLM improvisaba esas consultas, elegía columnas y
  umbrales a su criterio y nunca encontró la venta atípica plantada en la evaluación.
- **Critic** ([critic.py](src/analista/agents/critic.py)): primero una verificación sin LLM
  (cada cifra tiene que figurar en el resultado de la consulta que cita; las celdas de una
  tabla citada, también); si pasa, una revisión con el modelo principal (¿la consulta
  responde la pregunta?, ¿se usaron bien las columnas?). Puede devolver el trabajo al Analyst
  una vez. Las respuestas que solo citan consultas de la revisión estándar no pasan por la
  revisión con LLM: esas consultas son correctas por construcción.
- **Reporter** ([reporter.py](src/analista/agents/reporter.py)): el informe Markdown lo arma
  código, copiando las respuestas verificadas. Con varias subpreguntas, un LLM escribe la
  conclusión, que pasa por la misma verificación; si no la pasa, se omite.
- **Números sin cita**: todo número de una respuesta tiene que citar su consulta (`[qN]`),
  salvo los que vienen en la pregunta, años y fechas. Si falta, se le pide al modelo una vez;
  si insiste, el informe lo marca como no verificado.
- **Visualizer** ([visualizer.py](src/analista/agents/visualizer.py) y
  [charts.py](src/analista/charts.py)): reglas fijas calculan qué gráficos son posibles con las
  consultas que respaldan cada respuesta (categorías → barras ordenadas; fechas → línea); el
  modelo chico elige entre esas opciones y les pone título. Un gráfico es una especificación
  (tipo, consulta, columnas, título) que hoy se dibuja con matplotlib y mañana puede dibujarse
  en la web.
- **Informe** ([output.py](src/analista/output.py), [pdf.py](src/analista/pdf.py)):
  `save_report` escribe `informe.md`, los `grafico_N.png` y `informe.pdf` (fpdf2, Python puro).
  El PDF solo incrusta los gráficos propios: el texto viene de un LLM que leyó datos del
  usuario, y una ruta de imagen inyectada podría filtrar archivos del servidor.
- **Trazas** ([tracing.py](src/analista/tracing.py)): con keys de Langfuse en `.env`, cada
  corrida queda registrada como un árbol: flujo → nodos → subgrafo del Analyst → llamadas al
  modelo (prompt, respuesta, tokens, latencia), cada SQL ejecutado (también los que fallan) y
  la verificación determinista del Critic. Sin keys no se traza y todo funciona igual. Se
  integra por el `config` de LangChain, así que cambiar de proveedor es cambiar un callback.
- **Evaluación** ([src/analista/evaluation/](src/analista/evaluation/)):
  - Un generador crea un CSV de ventas "sucio" (latin-1, `;`, coma decimal, `$`, `%`, títulos,
    fila Total, nota al pie) con patrones y anomalías plantadas a propósito (fila duplicada,
    cantidad atípica, devolución negativa, filas sin sucursal). Las respuestas correctas las
    calcula el generador; un test verifica que la ingesta las reproduce exactamente.
  - Casos numéricos (pasan solo con una cifra verificada), de categoría, de anomalías
    (recall) y sin respuesta posible. Se miden también trayectorias: errores de SQL,
    recuperación, máximo de reintentos, rechazos del Critic.
  - El Critic se evalúa aparte, con respuestas correctas y con errores plantados.
  - Compara el sistema multi-agente con un solo agente (el Analyst con las mismas
    herramientas). Las respuestas del LLM se guardan en caché (`.cache/llm.sqlite`): repetir
    la evaluación no gasta tokens.
