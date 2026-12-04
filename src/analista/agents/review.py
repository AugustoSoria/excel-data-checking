"""Revisión estándar de calidad de datos, para las preguntas exploratorias ("¿hay algo raro?").

Las consultas se arman con las columnas reales y se ejecutan antes del Analyst, que solo
tiene que explicar los resultados (y puede consultar más si hace falta). Cuando el LLM las
escribía, daba vueltas (10 consultas, varias repetidas), elegía columnas o umbrales a su
criterio y una sola pregunta llegó a costar 64k tokens. Armadas acá son correctas por
construcción, cuestan cero tokens y cada resultado es verificable.

Los valores extremos se buscan con la regla de Tukey a 3·IQR ("muy lejos" del rango
intercuartílico): depende solo de la distribución de cada columna y, a diferencia de 1,5·IQR,
no marca como raros los importes altos normales de una distribución asimétrica (en los datos
sintéticos, 1,5·IQR marcaba 16 importes; 3·IQR, solo la venta plantada). Una columna con
IQR = 0 (casi todos los valores iguales) se saltea: ahí cualquier valor distinto quedaría
"fuera" de un rango vacío.
"""

from __future__ import annotations

from ..ingest import TableInfo

MAX_SUBQUESTIONS = 4
TUKEY_K = 3
LIST_LIMIT = 20  # filas que se listan por hallazgo (el total sale de count(*) OVER ())


def standard_review(tables: list[TableInfo]) -> list[dict]:
    """[{"pregunta": str, "consultas": [{"proposito": str, "explicacion": str, "sql": str}]}],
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
            "pregunta": f"¿Cuántos valores faltantes (nulos) tiene cada columna de {where}? "
                        "¿En qué filas están?",
            "consultas": [q for t in tables for q in _nulls(t)],
        },
    ]
    if numeric:
        checks += [
            {
                "pregunta": f"¿Hay valores negativos en {cols}? ¿En qué filas están?",
                "consultas": [q for t in tables if (q := _negatives(t))],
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
        "explicacion": "Junta las filas que tienen todas sus columnas iguales y se queda con las que "
                       "aparecen más de una vez. «veces» es cuántas veces aparece cada una y "
                       f"«grupos_repetidos», cuántas filas distintas están repetidas (se listan hasta {LIST_LIMIT}).",
        "sql": f"SELECT *, count(*) OVER () AS grupos_repetidos FROM ("
               f"SELECT *, count(*) AS veces FROM {_q(t.name)} GROUP BY ALL HAVING count(*) > 1) "
               f"ORDER BY veces DESC LIMIT {LIST_LIMIT}",
    }


def _nulls(t: TableInfo) -> list[dict]:
    names = [c.name for c in t.columns]
    counts = ", ".join(f"count(*) FILTER (WHERE {_q(n)} IS NULL) AS {_q(n)}" for n in names)
    any_null = " OR ".join(f"{_q(n)} IS NULL" for n in names)
    return [
        {"proposito": f"Cantidad de valores nulos por columna en {t.name}",
         "explicacion": "Cuenta, en cada columna, cuántas filas tienen la celda vacía.",
         "sql": f"SELECT {counts} FROM {_q(t.name)}"},
        {"proposito": f"Filas de {t.name} con algún valor nulo",
         "explicacion": f"Lista las filas que tienen al menos una celda vacía (hasta {LIST_LIMIT}). "
                        "«filas_con_nulos» es el total de esas filas.",
         "sql": f"SELECT *, count(*) OVER () AS filas_con_nulos FROM {_q(t.name)} "
                f"WHERE {any_null} LIMIT {LIST_LIMIT}"},
    ]


def _numeric(t: TableInfo) -> list[str]:
    return [c.name for c in t.columns if c.kind in ("integer", "float")]


def _negatives(t: TableInfo) -> dict | None:
    names = _numeric(t)
    if not names:
        return None
    cond = " OR ".join(f"{_q(n)} < 0" for n in names)
    return {"proposito": f"Filas de {t.name} con algún valor negativo",
            "explicacion": f"Lista las filas con algún número menor que cero en {_join(names)} "
                           f"(hasta {LIST_LIMIT}). «filas_con_negativos» es el total de esas filas.",
            "sql": f"SELECT *, count(*) OVER () AS filas_con_negativos FROM {_q(t.name)} "
                   f"WHERE {cond} LIMIT {LIST_LIMIT}"}


def _extremes(t: TableInfo) -> list[dict]:
    names = _numeric(t)
    if not names:
        return []
    k = TUKEY_K
    limits = " UNION ALL ".join(
        f"SELECT '{n}' AS columna, q1, q3, q3 - q1 AS iqr, q1 - {k} * (q3 - q1) AS limite_inferior, "
        f"q3 + {k} * (q3 - q1) AS limite_superior FROM (SELECT quantile_cont({_q(n)}, 0.25) AS q1, "
        f"quantile_cont({_q(n)}, 0.75) AS q3 FROM {_q(t.name)})"
        for n in names
    )
    quartiles = ", ".join(
        f"quantile_cont({_q(n)}, 0.25) AS {_q(n + '__q1')}, quantile_cont({_q(n)}, 0.75) AS {_q(n + '__q3')}"
        for n in names
    )
    outside = []
    for n in names:
        q1, q3, v = _q(n + "__q1"), _q(n + "__q3"), f"t.{_q(n)}"
        outside.append(f"({q3} > {q1} AND ({v} < {q1} - {k} * ({q3} - {q1}) OR {v} > {q3} + {k} * ({q3} - {q1})))")
    flagged = " || ".join(
        f"CASE WHEN {cond} THEN '{n} ' ELSE '' END" for n, cond in zip(names, outside)
    )
    return [
        {"proposito": f"Límites de Tukey ({k}·IQR) de cada columna numérica de {t.name}",
         "explicacion": "Para cada columna numérica calcula el primer cuartil (el valor que deja por "
                        "debajo al 25 % de las filas) y el tercero (al 75 %). La distancia entre los dos "
                        f"es el rango intercuartílico (IQR). Un valor es extremo si está más de {k} IQR "
                        "por debajo del primer cuartil o por encima del tercero.",
         "sql": limits},
        {"proposito": f"Filas de {t.name} fuera de los límites de Tukey ({k}·IQR)",
         "explicacion": f"Lista las filas con algún valor fuera de esos límites (hasta {LIST_LIMIT}) y en "
                        "qué columnas. «filas_extremas» es el total de esas filas.",
         "sql": f"SELECT t.*, trim({flagged}) AS columnas_fuera_de_rango, count(*) OVER () AS filas_extremas "
                f"FROM {_q(t.name)} AS t, (SELECT {quartiles} FROM {_q(t.name)}) AS l "
                f"WHERE {' OR '.join(outside)} LIMIT {LIST_LIMIT}"},
    ]


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " y " + items[-1]
