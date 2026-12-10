"""Revisión estándar de calidad de datos, para las preguntas exploratorias ("¿hay algo raro?").

Las consultas se arman con las columnas reales y se ejecutan antes del Analyst, que solo
tiene que explicar los resultados (y puede consultar más si hace falta). Cuando el LLM las
escribía, daba vueltas (10 consultas, varias repetidas), elegía columnas o umbrales a su
criterio y una sola pregunta llegó a costar 64k tokens. Armadas acá son correctas por
construcción, cuestan cero tokens y cada resultado es verificable.

Cuatro revisiones (cada una es una vuelta del Analyst, así que no conviene sumar más):
1. Filas duplicadas.
2. Datos faltantes y valores que parecen mal escritos: una categoría que aparece una o dos
   veces en una columna de pocos valores ("S1" entre 168 "SI" y 1.886 "NO").
3. Valores imposibles o incoherentes: negativos, y dos columnas que suelen guardar una la otra
   multiplicada por un factor estable (una cotización, una conversión de unidades) pero que en
   algunas filas son iguales: ahí no se aplicó la conversión. Caso real (locales en venta en
   CABA, 2020): en 2.024 filas el precio por m² en pesos era igual al de dólares.
4. Valores extremos, con la regla de Tukey a 3·IQR ("muy lejos" del rango intercuartílico).
   A diferencia de 1,5·IQR, no marca los importes altos normales de una distribución asimétrica
   (en los datos sintéticos, 1,5·IQR marcaba 16 importes; 3·IQR, solo la venta plantada). Una
   columna con IQR = 0 se saltea, y una donde más del 3 % de las filas queda "fuera" no se
   lista: es una distribución de cola larga, no un error (caso real: la antigüedad de los
   locales, casi siempre 0, marcaba como extremos 705 locales de 45 años o más). Las filas se
   ordenan por cuánto se alejan del límite: primero lo más raro.
"""

from __future__ import annotations

from ..ingest import TableInfo

MAX_SUBQUESTIONS = 4
TUKEY_K = 3
LIST_LIMIT = 20         # filas que se listan por hallazgo (el total sale de count(*) OVER ())
GROUPS_LIMIT = 50       # grupos de filas repetidas que se listan (la pregunta es cuáles son)
LONG_TAIL_SHARE = 0.03  # columnas con más filas "extremas" que esto: cola larga, no se listan
# Categorías casi únicas: en columnas de texto con pocos valores distintos y bastantes filas.
RARE_MAX_DISTINCT = 20
RARE_MIN_ROWS = 50
RARE_MAX_COUNT = 2
# Columnas incoherentes: factor habitual lejos de 1 y estable (el percentil 90 del cociente no
# pasa del doble del percentil 10), e iguales en al menos el 1 % de las filas (y 5 o más).
FACTOR_MIN = 5
FACTOR_SPREAD_MAX = 2
EQUAL_MIN_SHARE = 0.01
EQUAL_MIN_ROWS = 5
MAX_PAIR_COLUMNS = 12   # columnas numéricas que se comparan de a pares


def standard_review(tables: list[TableInfo]) -> list[dict]:
    """[{"pregunta": str, "consultas": [{"proposito": str, "explicacion": str, "sql": str}]}],
    más "totales" en los listados: las columnas que repiten un total en cada fila (la primera,
    cuántas filas hay). La tabla que inserta el informe las muestra en el título.
    hasta 4 revisiones. La explicación (para quien no sabe SQL) se escribe acá, a mano: es exacta
    por construcción, como la consulta."""
    where = _join([t.name for t in tables])
    numeric = [(t, c.name) for t in tables for c in t.columns if c.kind in ("integer", "float")]
    cols = _join([f"{t.name}.{c}" if len(tables) > 1 else c for t, c in numeric]) if numeric else ""
    checks = [
        {
            "pregunta": f"¿Hay filas duplicadas exactas (todas las columnas iguales) en {where}? "
                        "¿Cuántos grupos de filas repetidas hay, cuántas veces se repite cada uno y cuáles son?",
            "consultas": [_duplicates(t) for t in tables],
        },
        {
            "pregunta": f"¿Cuántos valores faltantes (nulos) tiene cada columna de {where}, y en qué filas "
                        "están? ¿Hay categorías que aparecen solo una o dos veces y podrían estar mal escritas?",
            "consultas": [q for t in tables for q in [*_nulls(t), _rare_categories(t)] if q],
        },
    ]
    if numeric:
        checks += [
            {
                "pregunta": f"¿Hay valores negativos en {cols}? ¿Hay columnas que suelen ser una la otra "
                            "multiplicada por un factor (una cotización, una conversión) pero que en algunas "
                            "filas son iguales? ¿En qué filas pasa cada cosa?",
                "consultas": [q for t in tables for q in [_negatives(t), *_mismatched_columns(t)] if q],
            },
            {
                "pregunta": f"¿Qué filas tienen valores extremos en {cols} según la regla de Tukey "
                            f"(por debajo de Q1 - {TUKEY_K}·IQR o por encima de Q3 + {TUKEY_K}·IQR de cada columna)?",
                "consultas": [q for t in tables for q in _extremes(t)],
            },
        ]
    return checks[:MAX_SUBQUESTIONS]


def _duplicates(t: TableInfo) -> dict:
    return {
        "proposito": f"Grupos de filas idénticas en {t.name} (veces = cuántas veces aparece cada una)",
        "totales": ["grupos_repetidos", "filas_repetidas"],
        "calculadas": ["veces"],
        "explicacion": "Junta las filas que tienen todas sus columnas iguales y se queda con las que "
                       "aparecen más de una vez. «veces» es cuántas veces aparece cada una y "
                       f"«grupos_repetidos», cuántas filas distintas están repetidas (se listan hasta "
                       f"{GROUPS_LIMIT}). «filas_repetidas» suma las filas de todos esos grupos.",
        "sql": f"SELECT *, count(*) OVER () AS grupos_repetidos, CAST(sum(veces) OVER () AS BIGINT) "
               f"AS filas_repetidas FROM (SELECT *, count(*) AS veces FROM {_q(t.name)} GROUP BY ALL "
               f"HAVING count(*) > 1) ORDER BY veces DESC, {_q(t.columns[0].name)} LIMIT {GROUPS_LIMIT}",
    }


def _nulls(t: TableInfo) -> list[dict]:
    """Una fila por columna con nulos, y en cada fila con nulos, cuáles están vacías.

    Antes era una sola fila con una columna por columna de la tabla. Caso real (locales en
    venta): en "1 | 0 | 0 | … | 4520 | 0" el Analyst vio solo el 4520 y escribió que
    en_galeria era la única columna con nulos (direccion tenía 1); los revisores, con modelo
    chico o grande, tampoco vieron el 1."""
    names = [c.name for c in t.columns]
    counts = ", ".join(f"count(*) FILTER (WHERE {_q(n)} IS NULL) AS {_q(n)}" for n in names)
    any_null = " OR ".join(f"{_q(n)} IS NULL" for n in names)
    empty = ", ".join(f"CASE WHEN {_q(n)} IS NULL THEN '{_lit(n)}' END" for n in names)
    return [
        {"proposito": f"Valores nulos por columna en {t.name}",
         "explicacion": "Cuenta, en cada columna, cuántas filas tienen la celda vacía. Solo muestra "
                        "las columnas que tienen alguna; si no devuelve filas, no hay celdas vacías.",
         "sql": f"SELECT columna, nulos, round(100.0 * nulos / __filas, 2) AS porcentaje "
                f"FROM (SELECT count(*) AS __filas, {counts} FROM {_q(t.name)}) "
                f"UNPIVOT (nulos FOR columna IN ({', '.join(_q(n) for n in names)})) "
                f"WHERE nulos > 0 ORDER BY nulos DESC, columna"},
        # Primero las combinaciones de columnas vacías menos frecuentes: con 4520 filas sin
        # en_galeria, la única sin direccion no aparecía entre las primeras 20.
        {"proposito": f"Filas de {t.name} con algún valor nulo",
         "totales": ["filas_con_nulos"],
         "calculadas": ["columnas_vacias"],
         "explicacion": f"Lista las filas que tienen al menos una celda vacía (hasta {LIST_LIMIT}), "
                        "primero las de las combinaciones de columnas vacías menos frecuentes. "
                        "«columnas_vacias» dice cuáles están vacías en cada fila y «filas_con_nulos» "
                        "es el total de esas filas.",
         "sql": f"SELECT * EXCLUDE (__r, __veces) FROM (SELECT *, count(*) OVER (PARTITION BY columnas_vacias) "
                f"AS __veces FROM (SELECT *, concat_ws(', ', {empty}) AS columnas_vacias, "
                f"count(*) OVER () AS filas_con_nulos, rowid AS __r FROM {_q(t.name)} WHERE {any_null})) "
                f"ORDER BY __veces, __r LIMIT {LIST_LIMIT}"},
    ]


def _rare_categories(t: TableInfo) -> dict | None:
    texts = [c.name for c in t.columns if c.kind == "text"][:15]
    if not texts:
        return None
    parts = []
    for n in texts:
        c = _q(n)
        parts.append(
            f"SELECT '{_lit(n)}' AS columna, CAST({c} AS VARCHAR) AS valor, count(*) AS veces, "
            f"(SELECT string_agg(v || ' (' || k || ')', ', ' ORDER BY k DESC) FROM (SELECT CAST({c} AS VARCHAR) AS v, "
            f"count(*) AS k FROM {_q(t.name)} WHERE {c} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT 5)) "
            f"AS valores_frecuentes FROM {_q(t.name)} WHERE {c} IS NOT NULL GROUP BY {c} "
            f"HAVING count(*) <= {RARE_MAX_COUNT} "
            f"AND (SELECT count(DISTINCT {c}) FROM {_q(t.name)}) BETWEEN 2 AND {RARE_MAX_DISTINCT} "
            f"AND (SELECT count(*) FROM {_q(t.name)}) >= {RARE_MIN_ROWS}")
    return {
        "proposito": f"Categorías que aparecen solo una o dos veces en columnas de pocos valores de {t.name}",
        "conteos_en_texto": ["valores_frecuentes"],
        "explicacion": f"En cada columna de texto con entre 2 y {RARE_MAX_DISTINCT} valores distintos (y al menos "
                       f"{RARE_MIN_ROWS} filas), busca los valores que aparecen {RARE_MAX_COUNT} veces o menos: "
                       "suelen ser errores de tipeo de un valor frecuente. «valores_frecuentes» muestra los "
                       "más comunes de esa columna, para comparar.",
        "sql": " UNION ALL ".join(parts) + f" ORDER BY veces, columna LIMIT {LIST_LIMIT}",
    }


def _numeric(t: TableInfo) -> list[str]:
    return [c.name for c in t.columns if c.kind in ("integer", "float")]


def _negatives(t: TableInfo) -> dict | None:
    names = _numeric(t)
    if not names:
        return None
    cond = " OR ".join(f"{_q(n)} < 0" for n in names)
    return {"proposito": f"Filas de {t.name} con algún valor negativo",
            "totales": ["filas_con_negativos"],
            "explicacion": f"Lista las filas con algún número menor que cero en {_join(names)} "
                           f"(hasta {LIST_LIMIT}). «filas_con_negativos» es el total de esas filas.",
            "sql": f"SELECT *, count(*) OVER () AS filas_con_negativos FROM {_q(t.name)} "
                   f"WHERE {cond} LIMIT {LIST_LIMIT}"}


def _mismatched_columns(t: TableInfo) -> list[dict]:
    """Pares de columnas que suelen ser una la otra por un factor estable, pero iguales en
    algunas filas. Se compara en los dos sentidos (a/b y b/a): el factor grande es el que
    importa."""
    names = _numeric(t)[:MAX_PAIR_COLUMNS]
    if len(names) < 2:
        return []
    # La tabla en formato largo (una fila por celda numérica) cruzada consigo misma: así el SQL
    # no crece con la cantidad de pares (con una expresión por par, 8 columnas eran 40.000
    # caracteres, ilegibles en "Cómo se calculó" y demasiado para el pedido al Critic).
    casts = ", ".join(f"CAST({_q(n)} AS DOUBLE) AS {_q(n)}" for n in names)
    s = (f"WITH l AS (UNPIVOT (SELECT rowid AS fila, {casts} FROM {_q(t.name)}) "
         f"ON {', '.join(_q(n) for n in names)} INTO NAME columna VALUE valor), "
         f"p AS (SELECT a.columna, b.columna AS por, count(*) FILTER (WHERE a.valor = b.valor) AS iguales, "
         f"median(b.valor / a.valor) FILTER (WHERE a.valor <> b.valor AND a.valor > 0 AND b.valor > 0) AS factor, "
         f"quantile_cont(b.valor / a.valor, [0.1, 0.9]) FILTER (WHERE a.valor <> b.valor AND a.valor > 0 "
         f"AND b.valor > 0) AS p10_p90 FROM l AS a JOIN l AS b ON a.fila = b.fila AND a.columna <> b.columna "
         f"GROUP BY ALL), "
         f"f AS (SELECT columna, por, factor, iguales FROM p WHERE iguales >= greatest({EQUAL_MIN_ROWS}, "
         f"{EQUAL_MIN_SHARE} * (SELECT count(*) FROM {_q(t.name)})) AND factor >= {FACTOR_MIN} "
         f"AND p10_p90[2] <= {FACTOR_SPREAD_MAX} * p10_p90[1]) ")
    return [
        {"proposito": f"Columnas de {t.name} que suelen ser una la otra por un factor, pero son iguales en algunas filas",
         "explicacion": "Compara las columnas numéricas de a pares. Busca pares donde, en la mayoría de las "
                        f"filas, una es la otra multiplicada por un número estable de al menos {FACTOR_MIN} "
                        "(«relacion_habitual» dice cuál es cuál; «factor_habitual» es la mediana de ese "
                        "número, por ejemplo una cotización), pero que en algunas filas son "
                        "iguales («filas_iguales»): en esas filas probablemente no se aplicó la conversión.",
         # La relación, escrita entera. Antes eran dos columnas (columna = usdm2,
         # suele_ser_columna_por = pesosm2) y el Analyst la leyó al revés: "usdm2 es pesosm2
         # multiplicada por la cotización".
         "sql": f"{s}SELECT por || ' = ' || columna || ' × ' || replace(CAST(round(factor, 2) AS VARCHAR), '.', ',') "
                f"AS relacion_habitual, round(factor, 2) AS factor_habitual, "
                f"iguales AS filas_iguales, (SELECT count(*) FROM {_q(t.name)}) AS filas, "
                f"round(100.0 * iguales / (SELECT count(*) FROM {_q(t.name)}), 1) AS porcentaje_iguales FROM f "
                f"ORDER BY filas_iguales DESC"},
        {"proposito": f"Filas de {t.name} donde esas columnas son iguales",
         "totales": ["filas_con_columnas_iguales"],
         "calculadas": ["columnas_iguales"],
         "explicacion": f"Lista las filas donde se da esa igualdad (hasta {LIST_LIMIT}). «columnas_iguales» dice "
                        "qué par coincide y «filas_con_columnas_iguales», el total de esas filas.",
         "sql": f"{s}, e AS (SELECT a.fila, string_agg(f.columna || '=' || f.por, ' ') AS columnas_iguales "
                f"FROM f JOIN l AS a ON a.columna = f.columna JOIN l AS b ON b.fila = a.fila AND b.columna = f.por "
                f"WHERE a.valor = b.valor GROUP BY a.fila) "
                f"SELECT t.*, e.columnas_iguales, count(*) OVER () AS filas_con_columnas_iguales "
                f"FROM {_q(t.name)} AS t JOIN e ON t.rowid = e.fila ORDER BY e.fila LIMIT {LIST_LIMIT}"},
    ]


def _extremes(t: TableInfo) -> list[dict]:
    names = _numeric(t)
    if not names:
        return []
    k = TUKEY_K
    quartiles = ", ".join(
        f"quantile_cont({_q(n)}, 0.25) AS {_q(n + '__q1')}, quantile_cont({_q(n)}, 0.75) AS {_q(n + '__q3')}"
        for n in names
    )

    def outside(n: str, v: str) -> str:
        q1, q3 = _q(n + "__q1"), _q(n + "__q3")
        return f"({q3} > {q1} AND ({v} < {q1} - {k} * ({q3} - {q1}) OR {v} > {q3} + {k} * ({q3} - {q1})))"

    counts = ", ".join(f"count(*) FILTER (WHERE {outside(n, _q(n))}) AS {_q(n + '__fuera')}" for n in names)
    # Cuartiles, filas fuera de rango por columna y total de filas, en una fila.
    base = (f"WITH q AS (SELECT {quartiles} FROM {_q(t.name)}), "
            f"c AS (SELECT q.*, {counts}, count(*) AS filas FROM {_q(t.name)}, q GROUP BY ALL) ")

    def listed(n: str, v: str) -> str:
        return f"({outside(n, v)} AND {_q(n + '__fuera')} <= {LONG_TAIL_SHARE} * filas)"

    def distance(n: str, v: str) -> str:
        q1, q3 = _q(n + "__q1"), _q(n + "__q3")
        return (f"CASE WHEN {listed(n, v)} THEN greatest({v} - ({q3} + {k} * ({q3} - {q1})), "
                f"({q1} - {k} * ({q3} - {q1})) - {v}) / ({q3} - {q1}) ELSE 0 END")

    limits = " UNION ALL ".join(
        f"SELECT '{_lit(n)}' AS columna, {_q(n + '__q1')} AS q1, {_q(n + '__q3')} AS q3, "
        f"{_q(n + '__q3')} - {_q(n + '__q1')} AS iqr, "
        f"{_q(n + '__q1')} - {k} * ({_q(n + '__q3')} - {_q(n + '__q1')}) AS limite_inferior, "
        f"{_q(n + '__q3')} + {k} * ({_q(n + '__q3')} - {_q(n + '__q1')}) AS limite_superior, "
        f"{_q(n + '__fuera')} AS filas_fuera, round(100.0 * {_q(n + '__fuera')} / filas, 1) AS porcentaje_fuera, "
        f"CASE WHEN {_q(n + '__q3')} = {_q(n + '__q1')} THEN 'no: casi todos los valores son iguales' "
        f"WHEN {_q(n + '__fuera')} > {LONG_TAIL_SHARE} * filas THEN 'no: cola larga' ELSE 'sí' END AS se_listan "
        f"FROM c"
        for n in names
    )
    flagged = " || ".join(f"CASE WHEN {listed(n, 't.' + _q(n))} THEN '{_lit(n)} ' ELSE '' END" for n in names)
    far = f"greatest({', '.join(distance(n, 't.' + _q(n)) for n in names)})" if len(names) > 1 \
        else distance(names[0], "t." + _q(names[0]))
    pct = round(LONG_TAIL_SHARE * 100)
    return [
        {"proposito": f"Límites de Tukey ({k}·IQR) de cada columna numérica de {t.name}",
         "explicacion": "Para cada columna numérica calcula el primer cuartil (el valor que deja por "
                        "debajo al 25 % de las filas) y el tercero (al 75 %). La distancia entre los dos "
                        f"es el rango intercuartílico (IQR). Un valor es extremo si está más de {k} IQR "
                        "por debajo del primer cuartil o por encima del tercero. «filas_fuera» cuenta cuántos "
                        f"hay en cada columna; si son más del {pct} % de las filas («se_listan» = cola larga), "
                        "la columna tiene muchos valores altos normales y sus filas no se listan como raras.",
         "sql": base + limits},
        {"proposito": f"Filas de {t.name} fuera de los límites de Tukey ({k}·IQR), las más alejadas primero",
         "totales": ["filas_extremas"],
         "calculadas": ["columnas_fuera_de_rango", "distancia_iqr"],
         "explicacion": f"Lista las filas con algún valor fuera de esos límites (hasta {LIST_LIMIT}), sin contar "
                        "las columnas de cola larga, ordenadas por cuánto se alejan: «distancia_iqr» es cuántos "
                        "IQR pasan del límite, en la columna donde más se alejan (no es una suma). «columnas_fuera_de_rango» dice en qué columnas y "
                        "«filas_extremas», el total de esas filas.",
         "sql": f"{base}SELECT t.*, trim({flagged}) AS columnas_fuera_de_rango, round({far}, 1) AS distancia_iqr, "
                f"count(*) OVER () AS filas_extremas FROM {_q(t.name)} AS t, c "
                f"WHERE {' OR '.join(listed(n, 't.' + _q(n)) for n in names)} "
                f"ORDER BY distancia_iqr DESC LIMIT {LIST_LIMIT}"},
    ]


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _lit(text: str) -> str:
    return text.replace("'", "''")


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " y " + items[-1]
