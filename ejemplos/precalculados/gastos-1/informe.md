# ¿Hay algo raro en estos gastos?

## ¿Hay filas duplicadas exactas (todas las columnas iguales) en gastos? ¿Cuántos grupos de filas repetidas hay, cuántas veces se repite cada uno y cuáles son?

No hay filas duplicadas exactas en la tabla **gastos**; cada registro es único.

**Número total de grupos de filas duplicadas**: 0

**Detalle de los grupos (si existieran)**: la consulta que busca combinaciones idénticas con más de una aparición no devolvió filas, por lo que no hay grupos que listar.

## ¿Cuántos valores faltantes (nulos) tiene cada columna de gastos? ¿En qué filas están?

**Valores faltantes (nulos) por columna en la tabla gastos**  

| columna | nulos |
|---------|-------|
| fecha | 0 |
| rubro | 0 |
| proveedor | 1 |
| cuit | 1 |
| importe | 0 |
| descuento | 0 |
| observaciones | 4 |

Los valores provienen de la consulta que cuenta los nulos por columna.

**Filas que contienen al menos un valor nulo**  

Filas con algún valor nulo:
| fila | fecha | rubro | proveedor | cuit | importe | descuento | observaciones |
|------|-------|-------|-----------|------|---------|-----------|----------------|
| 1 | 2026-01-05 | Librería | Papelera del Centro | 03-71234567-9 | 12345.5 | 5 | NULL |
| 2 | 2026-02-14 | Librería | Papelera del Centro | 03-71234567-9 | 3410 | 10 | NULL |
| 3 | 2026-03-02 | Servicios | Aguas Cordobesas | 30-55512345-6 | 18990.1 | 0 | NULL |
| 4 | 2026-03-21 | Mantenimiento | Ferretería Ñandú | 27-23456789-0 | 27600 | 2.5 | NULL |
| 5 | 2026-03-30 | Viáticos | NULL | NULL | 4250 | 0 | sin comprobante |

## ¿Hay valores negativos en importe y descuento? ¿En qué filas están?

Sí, hay valores negativos en la columna **importe**.  

La única fila con un importe negativo es:

| fecha | rubro | proveedor | cuit | importe | descuento | observaciones |
|-------|-------|-----------|------|---------|-----------|----------------|
| 2026-02-28 | Viáticos | Taxi Córdoba | 20-12345678-3 | -1500 | 0 | reintegro |

No existen valores negativos en la columna **descuento**.

## ¿Qué filas tienen valores extremos en importe y descuento según la regla de Tukey (por debajo de Q1 - 3·IQR o por encima de Q3 + 3·IQR de cada columna)?

Los valores límite de Tukey (3 · IQR) que se usan para identificar valores extremos fueron obtenidos con la consulta **q10**:

| columna   | q1   | q3      | iqr    | límite inferior | límite superior |
|-----------|------|---------|--------|-----------------|-----------------|
| importe   | 4250 | 18990.1 | 14740.1| **‑39 970.3**   | **63 210.4**    |
| descuento | 0    | 2.5     | 2.5    | **‑7.5**        | **10**          |

Los límites inferiores y superiores aparecen en la fila “límite inferior” y “límite superior” de esa tabla, por lo que se citan como.

Al comparar cada fila de la tabla **gastos** con esos límites (consulta **q12**), no se encontró ninguna fila cuyo **importe** o **descuento** estuviera por debajo del límite inferior ni por encima del límite superior. Por lo tanto, **no hay filas con valores extremos según la regla de Tukey**.

> Filas fuera de los límites de Tukey (3·IQR) – resultado de la consulta **q12**:  
> (no se devolvió ninguna fila)

## Advertencias

- El número “0” proviene de la consulta que cuenta los grupos de filas idénticas con más de una aparición. No se calculó manualmente.
- La columna proveedor tiene 1 nulo, la columna cuit tiene 1 nulo y la columna observaciones tiene 4 nulos, tal como muestra la cuenta de nulos [q6].
- Todas las filas listadas en la tabla anterior son exactamente las que aparecen en el resultado de la consulta [q7]; el campo filas_con_nulos indica que en cada una de esas filas hay al menos un valor nulo. No se encontraron valores nulos en las demás columnas.
- En «¿Cuántos valores faltantes (nulos) tiene cada columna de gastos? ¿En qué filas están?», el revisor señaló un posible problema que no se pudo corregir: La cifra 1.0 (celda de tabla: 1) no figura en el resultado de q7. Si es un cálculo (porcentaje, diferencia, promedio, suma), hacelo en SQL y citá esa consulta.
- En «¿Cuántos valores faltantes (nulos) tiene cada columna de gastos? ¿En qué filas están?», el revisor señaló un posible problema que no se pudo corregir: La cifra 2.0 (celda de tabla: 2) no figura en el resultado de q7. Si es un cálculo (porcentaje, diferencia, promedio, suma), hacelo en SQL y citá esa consulta.
- En «¿Cuántos valores faltantes (nulos) tiene cada columna de gastos? ¿En qué filas están?», el revisor señaló un posible problema que no se pudo corregir: La cifra 3.0 (celda de tabla: 3) no figura en el resultado de q7. Si es un cálculo (porcentaje, diferencia, promedio, suma), hacelo en SQL y citá esa consulta.
- En «¿Cuántos valores faltantes (nulos) tiene cada columna de gastos? ¿En qué filas están?», el revisor señaló un posible problema que no se pudo corregir: La cifra 4.0 (celda de tabla: 4) no figura en el resultado de q7. Si es un cálculo (porcentaje, diferencia, promedio, suma), hacelo en SQL y citá esa consulta.
- La consulta buscó filas donde `importe < 0` o `descuento < 0`. Sólo se encontró una fila con `importe` negativo y ninguna con `descuento` negativo.
- Los valores numéricos citados (‑39 970.3, 63 210.4, ‑7.5 y 10) provienen exclusivamente de la consulta q10.
- La ausencia de valores extremos se basa en la regla de Tukey con un factor de 3 · IQR; con un factor diferente (por ejemplo 1.5 · IQR) podrían aparecer valores atípicos.
- En «¿Qué filas tienen valores extremos en importe y descuento según la regla de Tukey (por debajo de Q1 - 3·IQR o por encima de Q3 + 3·IQR de cada columna)?», estos números no se pudieron verificar contra una consulta: 1.5.
- No se incluyó una conclusión general porque no se pudieron verificar sus cifras.

## Sobre los datos

- El archivo estaba en cp1252; se convirtió a UTF-8.
- Se ignoraron 2 fila(s) antes del encabezado (títulos o notas).
- Se ignoraron 1 fila(s) de notas al pie.
- Se excluyeron 1 fila(s) de 'Total'/'Subtotal' para no contar dos veces.
- Columna 'Descuento': tenía valores con '%'; se guardaron como número de porcentaje (12,5% → 12.5).

## Cómo se calculó

**q3**: Obtener el número total de grupos de filas duplicadas

Se cuenta cuántos grupos de filas idénticas aparecen más de una vez; si no hay ninguno el resultado es 0

Resultado:

| total_grupos |
| --- |
| 0 |

```sql
SELECT COUNT(*) AS total_grupos FROM (SELECT COUNT(*) AS veces FROM gastos GROUP BY fecha, rubro, proveedor, cuit, importe, descuento, observaciones HAVING COUNT(*) > 1) sub
```

**q6**: Cantidad de valores nulos por columna en gastos

Cuenta, en cada columna, cuántas filas tienen la celda vacía.

Resultado:

| fecha | rubro | proveedor | cuit | importe | descuento | observaciones |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | 0 | 1 | 1 | 0 | 0 | 4 |

```sql
SELECT count(*) FILTER (WHERE "fecha" IS NULL) AS "fecha", count(*) FILTER (WHERE "rubro" IS NULL) AS "rubro", count(*) FILTER (WHERE "proveedor" IS NULL) AS "proveedor", count(*) FILTER (WHERE "cuit" IS NULL) AS "cuit", count(*) FILTER (WHERE "importe" IS NULL) AS "importe", count(*) FILTER (WHERE "descuento" IS NULL) AS "descuento", count(*) FILTER (WHERE "observaciones" IS NULL) AS "observaciones" FROM "gastos"
```

**q7**: Filas de gastos con algún valor nulo

Lista las filas que tienen al menos una celda vacía (hasta 20). «filas_con_nulos» es el total de esas filas.

Resultado:

| fecha | rubro | proveedor | cuit | importe | descuento | observaciones | filas_con_nulos |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-01-05 | Librería | Papelera del Centro | 03-71234567-9 | 12.345,50 | 5 | (vacío) | 5 |
| 2026-02-14 | Librería | Papelera del Centro | 03-71234567-9 | 3410 | 10 | (vacío) | 5 |
| 2026-03-02 | Servicios | Aguas Cordobesas | 30-55512345-6 | 18.990,10 | 0 | (vacío) | 5 |
| 2026-03-21 | Mantenimiento | Ferretería Ñandú | 27-23456789-0 | 27.600 | 2,50 | (vacío) | 5 |
| 2026-03-30 | Viáticos | (vacío) | (vacío) | 4250 | 0 | sin comprobante | 5 |

```sql
SELECT *, count(*) OVER () AS filas_con_nulos FROM "gastos" WHERE "fecha" IS NULL OR "rubro" IS NULL OR "proveedor" IS NULL OR "cuit" IS NULL OR "importe" IS NULL OR "descuento" IS NULL OR "observaciones" IS NULL LIMIT 20
```

**q9**: Encontrar filas donde el importe o el descuento son negativos

Se buscan los registros cuyo importe es menor que cero o cuyo descuento es menor que cero, mostrando todas sus columnas.

Resultado:

| fecha | rubro | proveedor | cuit | importe | descuento | observaciones | filas_con_negativos |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-02-28 | Viáticos | Taxi Córdoba | 20-12345678-3 | -1500 | 0 | reintegro | 1 |

```sql
SELECT *, CASE WHEN importe < 0 OR descuento < 0 THEN 1 ELSE 0 END AS filas_con_negativos FROM gastos WHERE importe < 0 OR descuento < 0
```

**q10**: Límites de Tukey (3·IQR) de cada columna numérica de gastos

Para cada columna numérica calcula el primer cuartil (el valor que deja por debajo al 25 % de las filas) y el tercero (al 75 %). La distancia entre los dos es el rango intercuartílico (IQR). Un valor es extremo si está más de 3 IQR por debajo del primer cuartil o por encima del tercero.

Resultado:

| columna | q1 | q3 | iqr | limite_inferior | limite_superior |
| --- | --- | --- | --- | --- | --- |
| importe | 4250 | 18.990,10 | 14.740,10 | -39.970,30 | 63.210,40 |
| descuento | 0 | 2,50 | 2,50 | -7,50 | 10 |

```sql
SELECT 'importe' AS columna, q1, q3, q3 - q1 AS iqr, q1 - 3 * (q3 - q1) AS limite_inferior, q3 + 3 * (q3 - q1) AS limite_superior FROM (SELECT quantile_cont("importe", 0.25) AS q1, quantile_cont("importe", 0.75) AS q3 FROM "gastos") UNION ALL SELECT 'descuento' AS columna, q1, q3, q3 - q1 AS iqr, q1 - 3 * (q3 - q1) AS limite_inferior, q3 + 3 * (q3 - q1) AS limite_superior FROM (SELECT quantile_cont("descuento", 0.25) AS q1, quantile_cont("descuento", 0.75) AS q3 FROM "gastos")
```
