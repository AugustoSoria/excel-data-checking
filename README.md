# Analista de datos multi-agente

Subí un CSV o Excel y hacé preguntas en lenguaje natural; recibí un informe con números,
gráficos y explicación.

## Instalación y tests

Requiere [uv](https://docs.astral.sh/uv/) y, para la interfaz, [Node](https://nodejs.org/) 20 o
más nuevo.

```
uv sync
copy .env.example .env
uv run pytest
uv run python -m analista.evaluation
```

En `.env` va la API key de Groq (gratis en https://console.groq.com/keys). Los tests no la
necesitan: usan un LLM simulado.

Para levantar la demo en desarrollo, en dos consolas:

```
uv run uvicorn analista.api.server:app --reload --port 8000
cd web && npm install && npm run dev
```

La interfaz queda en http://localhost:5173 (Vite manda `/api` a la API en el puerto 8000).
Con la interfaz compilada (`cd web && npm run build`), la API sirve `web/dist` en `/` y
alcanza con `uv run uvicorn analista.api.server:app`: en producción es un solo servicio.

## Demo pública

Una API en FastAPI ([server.py](src/analista/api/server.py)) y una interfaz en React
([web/](web/)). La interfaz muestra el turno de cada agente mientras trabaja: quién tiene el
turno, con qué modelo, cuántos tokens lleva, cada consulta SQL y la vuelta al Analyst cuando
el Critic rechaza una respuesta. Los eventos salen de un callback de LangChain
([events.py](src/analista/demo/events.py)) y llegan al navegador por Server-Sent Events.

Es una app de una sola pantalla: a la izquierda, los datos y las corridas grabadas; al centro,
la conversación.
- **Tus datos**: un archivo de prueba o uno propio (CSV o .xlsx, hasta 2 MB) → pregunta → el
  plan del Planner para aprobar o editar → los agentes en vivo → informe con gráficos y
  descarga en PDF o Markdown. Las preguntas sobre el mismo archivo quedan una debajo de la
  otra. Si Groq se corta a mitad de camino, se reintenta desde donde quedó. Con **Ver datos**
  se puede mirar la tabla tal como la consultan los agentes (ordenar, buscar una cifra del
  informe) y descargar el archivo original.
- **Archivos de prueba**: gastos de una oficina (propio, con una instrucción escondida en una
  celda), locales en venta en CABA en 2020 (datos abiertos del Gobierno de la Ciudad, con
  errores reales: el precio por m² en pesos igual al de dólares en el primer trimestre, "S1"
  en lugar de "SI") y patentamientos de autos por provincia de 2000 a noviembre de 2026
  (datos abiertos del DNRPA, con el último año incompleto).
- **Corridas grabadas**: una o dos corridas reales por archivo de prueba. Se
  reproduce el trabajo de los agentes con sus tiempos reales y después se muestra el informe,
  con su **traza pública en Langfuse**. No gastan tokens. Se generan con
  `uv run python -m analista.demo.precompute` (con `--rehacer` se regeneran los que ya están).

Responde con la key de Groq del autor, con dos límites por día
([limits.py](src/analista/demo/limits.py)):
- **Presupuesto global de tokens** (por defecto 250.000 entre todos los modelos): es lo que
  protege el cupo. Una pregunta solo empieza si queda margen para una pregunta cara (40.000),
  así no se corta a mitad de un análisis.
- **Preguntas por visitante** (por defecto 3, por IP): es un límite de cortesía, no de
  seguridad. La IP sale de `X-Forwarded-For`, que se puede falsear, y varias personas pueden
  compartir una. Las IP no se guardan: se guarda un hash con sal.

Cada visitante trabaja en una carpeta temporal propia, con nombre aleatorio, que se borra
después de 2 horas sin uso. Sus preguntas no se trazan en Langfuse (las trazas guardarían sus
datos en la cuenta del autor), salvo que se active `DEMO_TRAZAR_VISITANTES=1`.

Variables de entorno de la demo: `GROQ_API_KEY`, `DEMO_SAL_IP` (un texto al azar) y, opcionales,
`DEMO_TOKENS_POR_DIA`, `DEMO_PREGUNTAS_POR_IP`, `DEMO_TOKENS_MINIMOS` y `DEMO_CARPETA`. Las
sesiones y corridas viven en memoria: la API tiene que correr en un solo proceso (un solo
worker de uvicorn). Los contadores de uso viven en el disco: si el hosting lo borra al
reiniciar, vuelven a cero ese día.

### Deploy

El [Dockerfile](Dockerfile) compila la interfaz con Node y arma la API con uv: queda un solo
servicio en el puerto 8000 (o el de `PORT`). Para probarlo local:

```
docker build -t analista .
docker run --rm -p 8000:8000 --env-file .env analista
```

Entra en una instancia de 512 MB: medido en el contenedor, en reposo ocupa ~130 MB y con una
pregunta con gráfico y PDF, ~200 MB. Los archivos subidos tienen un máximo de 2 MB (un Excel,
además, de 40 MB descomprimido), y las subidas más grandes se cortan por el `Content-Length`
antes de leerlas.

En [Render](https://render.com) (plan gratuito): New → Web Service desde el repo de GitHub.
Render detecta el Dockerfile; elegir la instancia **Free** y, en las opciones avanzadas, el
health check en `/api/info`. El puerto no se configura: Render lo pasa en `PORT`. Variables:
`GROQ_API_KEY` y `DEMO_SAL_IP`. Las keys de Langfuse no hacen falta: los links a las trazas
públicas de los ejemplos ya están en su `meta.json`, y las preguntas de los visitantes no se
trazan. Cada push a la rama elegida vuelve a desplegar.

La instancia gratuita se duerme a los 15 minutos sin visitas y tarda alrededor de un minuto
en despertar; el disco se borra en cada reinicio (los contadores de uso vuelven a cero).

## Resultados de la evaluación

Corrida del 07/12/2026 con `openai/gpt-oss-120b` (modelo principal) y `openai/gpt-oss-20b`
(modelo chico), sobre el dataset sintético de 353 ventas, casi sin caché (11 de 107 llamadas).
Se compara el sistema multi-agente con un solo agente (el Analyst con las mismas
herramientas). Los números se corrigen tal como están escritos en la respuesta, con su cita,
hasta su último decimal.

| Sistema | Aciertos | Numéricas | Categorías | Anomalías (recall) | Sin respuesta | Tokens/pregunta | Segundos/pregunta |
|---|---|---|---|---|---|---|---|
| Multi-agente | 9/9 | 4/4 | 3/3 | 100 % | 1/1 | 13.739 | 64,0 |
| Un solo agente | 7/9 | 3/4 | 3/3 | 25 % | 1/1 | 6.694 | 29,4 |

- **Un número mal copiado:** en "ticket", el agente único escribió 99.410,93 cuando la
  consulta devolvió 99.409,93. En el multi-agente, la verificación determinista del Critic
  compara cada número escrito con el resultado que cita y rechaza ese error (ver Diseño).
  Hasta la corrida del 30/11, la evaluación corregía con las cifras que extrae el modelo chico,
  que copia el valor del resultado y no el del texto, y un error así pasaba como acierto.
- **Dos fallas de la corrida anterior, corregidas en el código:**
  - "¿Cuántos clientes distintos compraron?" se respondía bien (150), pero con la cita después
    de un año ("… en 2025 [q1]"); el sistema le asignaba la cita al año y daba el 150 por no
    verificado. Ahora los años no se quedan con la cita.
  - "Importe después de descuentos": los dos sistemas sumaron `importe` suponiendo que ya
    tenía el descuento, y el Critic lo aprobó. Solo se podía deducir de las filas de ejemplo.
    Ahora el perfil comprueba sobre todas las filas qué columnas son producto de otras
    ("importe = cantidad × precio_unitario: no tiene aplicado descuento").
- **Critic con errores plantados:** detectó 3 de 3 respuestas con errores (porcentaje tratado
  como monto, suma en lugar de promedio, período sin filtrar) y no rechazó ninguna de las 3
  correctas.
- **La diferencia más grande está en la pregunta exploratoria.** En "¿hay algo raro en estos
  datos?", el multi-agente encuentra las 4 anomalías plantadas gracias a la revisión
  estándar; el agente único, 1. En las preguntas concretas la diferencia es de un caso: con 9
  casos, no alcanza para afirmar que uno sea más preciso que el otro.
- **Costo:** el multi-agente gasta 2,1 veces más tokens y tarda 2,2 veces más. La pregunta
  exploratoria sola consume unos 49.400 tokens del modelo grande y 10.800 del chico (4
  subpreguntas, cada una con su respuesta y su verificación), y tarda unos 5 minutos y medio.
- **Recuperación de errores de SQL:** en estas corridas no hubo errores de SQL. En corridas
  anteriores el Analyst se recuperó de los que tuvo; además, los tests la cubren con un LLM
  simulado.
- **Afirmaciones sin respaldo en la revisión estándar:** la verificación determinista
  comprueba los números, no las afirmaciones en texto. En la corrida del 30/11 llegó al
  informe una advertencia falsa: "también aparecen valores nulos en otras columnas", cuando
  solo `sucursal` tiene nulos. Desde el 08/12 esas respuestas pasan por el Critic liviano
  (ver Diseño); esta corrida es anterior, y también lo es a las tablas y citas que pone el
  código en esa revisión.
- **Limitación conocida, la pregunta exploratoria en tablas anchas:** con los locales en venta
  (12 columnas), el 10/12 el informe decía que una dirección se repetía 14 veces. Eran 3: el
  modelo leyó la columna de la comuna. La tabla, que la inserta el código, estaba bien, pero
  la frase pasó los controles porque el 14 figura en esa fila, y el Critic liviano la rechazó
  la primera vez y la aprobó la segunda. Esa corrida gastó unos 80.000 tokens. Por eso esa
  pregunta no está entre las corridas grabadas de ese archivo.

El detalle por caso y las trayectorias quedan en `evals/resultados/` al correr la
evaluación. La evaluación corre sin modelos de respaldo, para comparar siempre los mismos
modelos.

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
  umbrales a su criterio y nunca encontró la venta atípica plantada en la evaluación. Con
  datos reales se sumaron tres cosas:
  - **Columnas que no aplicaron una conversión**: dos columnas donde una suele ser la otra por
    un factor estable (una cotización) pero que en algunas filas son iguales. En los locales en
    venta de CABA, el precio por m² en pesos era igual al de dólares en 2.024 filas.
  - **Categorías casi únicas** en columnas de pocos valores: "S1" entre "SI" y "NO".
  - **Extremos sin cola larga**: una columna donde más del 3 % de las filas queda fuera de los
    límites no se lista, porque eso no es un error sino una distribución con muchos valores altos
    normales. La antigüedad de los locales, casi siempre 0, marcaba 705 locales de 45 años
    o más. Las filas se ordenan por cuánto se alejan del límite.

  Las tablas de esta revisión las inserta el código desde el resultado de cada consulta: el
  Analyst escribe solo la explicación y marca con `{{tabla q1}}` dónde va cada una. Copiando a
  mano una tabla de 46 filas y 13 columnas, el modelo puso el número de comuna en la columna
  `veces` en 43 filas, y solo esa subpregunta gastó unos 52.000 tokens.

  También pone el código las citas de los números que figuran en esos resultados, y lee de
  ahí las cifras a verificar. El modelo escribía bien los números pero sin citarlos, y el
  pedido de que los citara lo llevaba a recalcular lo que ya tenía: unos 55.000 de los
  114.000 tokens de una corrida. Un número que no está en ningún resultado sigue volviendo
  al modelo.
- **Critic** ([critic.py](src/analista/agents/critic.py)): primero una verificación sin LLM
  (cada cifra tiene que figurar en el resultado de la consulta que cita; las celdas de una
  tabla citada, también, y cada fila de la tabla tiene que ser una fila del resultado, con sus
  valores en las mismas columnas: una tabla copiada con una columna corrida pasaba porque
  cada número existía en algún lugar del resultado). Además, los números se leen del texto
  tal como están escritos y tienen que coincidir con el resultado hasta su último decimal: la
  extracción con el modelo
  chico copia el valor del resultado, así que un número mal copiado en el texto
  (11.241.222,22 por 11.241.221,22) pasaba como correcto. Revisando las trazas de la
  evaluación apareció un caso así que se había dado por bueno ("ticket": 99.410,93 en vez de
  99.409,93). Si pasa, una revisión con el modelo principal (¿la consulta
  responde la pregunta?, ¿se usaron bien las columnas?). Puede devolver el trabajo al Analyst
  una vez. Las respuestas que solo citan consultas de la revisión estándar no pasan por la
  revisión con el modelo principal, porque esas consultas son correctas por construcción. Sus
  afirmaciones en texto ("es la única columna con nulos") las revisa el **Critic liviano**:
  el modelo chico, sin el perfil ni el SQL, compara lo que dice la respuesta con los
  resultados. No gasta tokens del modelo grande; del chico usó entre 4.100 y 5.600 por
  respuesta en la primera corrida real (locales en venta), antes de que las tablas las
  insertara el código. Los
  resultados se le muestran con el nombre de la columna junto a cada valor
  (`columna=direccion; nulos=1`): con una fila de 12 columnas separadas por "|" atribuía mal
  los valores. Para que funcionara también hubo que cambiar la consulta de nulos. Antes era
  una fila con una columna por cada columna de la tabla ("1 | 0 | … | 4520"), y ni el
  Analyst ni el modelo grande veían el 1 entre los ceros. Ahora es una fila por cada columna
  que tiene nulos.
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
- **Recuperación ante fallas**:
  - *Modelos de respaldo* ([llm.py](src/analista/llm.py)): ante el límite por minuto de Groq
    se espera lo que Groq indica y se reintenta. Ante el límite por día, un modelo
    inexistente, un error del servidor o la red caída, se pasa enseguida al siguiente modelo
    (`gpt-oss-120b` → `gpt-oss-20b` → `qwen3.8-27b`; el chico, a Qwen), que tiene su propio
    cupo. Un 400 por una generación inválida no cambia de modelo: lo corrige el Analyst. Si
    respondió un respaldo, el informe lo dice.
  - *Checkpointer* ([checkpoints.py](src/analista/checkpoints.py)): el estado del flujo se
    guarda en SQLite después de cada nodo. Una pregunta que se cortó (cupo, red, proceso
    caído) se retoma con `resume_pipeline` desde el último nodo completo, sin volver a pagar
    lo ya analizado; las consultas nuevas siguen la numeración (`q3`, `q4`...). El estado solo
    puede volver a leerse como las clases propias del proyecto.
  - *Aprobación del plan* (interrupt): con `approve_plan=True`, el flujo se pausa después
    del Planner y devuelve el plan; se retoma aprobándolo o con un plan editado, aunque sea
    en otro proceso. Es lo que va a usar la interfaz para mostrar el plan antes de gastar
    tokens.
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
