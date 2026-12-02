# ¿Hay algo raro en estos gastos?

## ¿Hay filas duplicadas exactas (todas las columnas iguales) en gastos? ¿Cuántos grupos de filas repetidas hay, cuántas veces se repite cada uno y cuáles son?

No hay filas duplicadas exactas (todas las columnas iguales) en la tabla **gastos**.

- Número total de grupos de filas repetidas: **0**  

Como no existen grupos con más de una aparición, no hay filas que listar con su recuento.

## ¿Cuántos valores faltantes (nulos) tiene cada columna de gastos? ¿En qué filas están?

**Valores nulos por columna en `gastos`**:

| columna        | nulos |
|----------------|------- |
| fecha          | 0 |
| rubro          | 0 |
| proveedor      | 1 |
| cuit           | 1 |
| importe        | 0 |
| descuento      | 0 |
| observaciones  | 4 |

**Filas que contienen valores nulos** (se muestra la fila completa y el número de columnas nulas en esa fila):

| fecha       | rubro      | proveedor          | cuit          | importe | descuento | observaciones   | filas_con_nulos |
|-------------|------------|--------------------|---------------|---------|-----------|------------------|----------------- |
| 2026-01-05  | Librería   | Papelera del Centro| 03-71234567-9 | 12345.5 | 5         | NULL             | 5 |
| 2026-02-14  | Librería   | Papelera del Centro| 03-71234567-9 | 3410    | 10        | NULL             | 5 |
| 2026-03-02  | Servicios  | Aguas Cordobesas   | 30-55512345-6 | 18990.1 | 0         | NULL             | 5 |
| 2026-03-21  | Mantenimiento| Ferretería Ñandú | 27-23456789-0 | 27600   | 2.5       | NULL             | 5 |
| 2026-03-30  | Viáticos   | NULL               | NULL          | 4250    | 0         | sin comprobante  | 5 |

## ¿Hay valores negativos en importe y descuento? ¿En qué filas están?

Sí, hay valores negativos en la columna **importe** y ninguno en **descuento**.

- **Importe negativo**:  
  - fila 1: 2026‑02‑28 | Viáticos | Taxi Córdoba | 20‑12345678‑3 | **‑1500** | 0 | reintegro

- **Descuento negativo**: no se encontró ningún registro con descuento menor que 0 (el único registro con valor negativo es el anterior, cuyo descuento es 0).

## ¿Qué filas tienen valores extremos en importe y descuento según la regla de Tukey (por debajo de Q1 - 3·IQR o por encima de Q3 + 3·IQR de cada columna)?

No hay filas que superen los límites de Tukey (3 · IQR) en ninguna de las columnas numéricas — ni en **importe** ni en **descuento** — según los cálculos realizados:

| columna   | límite inferior | límite superior |
|-----------|----------------|-----------------|
| importe   | –39 970,30     | 63 210,40       |
| descuento | –7,5           | 10,0            |

Todas las filas de la tabla **gastos** tienen valores dentro de esos rangos.  

**Filas fuera de los límites de Tukey (3·IQR):** *ninguna*.

## Advertencias

- La consulta cuenta los grupos que aparecen más de una vez; al obtener 0, se concluye que no hay duplicados exactos.
- La columna `observaciones` tiene 4 valores nulos, mientras que `proveedor` y `cuit` tienen cada una 1 valor nulo. Todas esas filas aparecen listadas en la tabla anterior. No se detectaron nulos en las demás columnas.
- Los límites se calcularon con la regla de Tukey usando 3 · IQR (Q1 – 3·IQR y Q3 + 3·IQR) para cada columna numérica, tal como se muestra en la consulta [q7].
- Un valor igual al límite superior (por ejemplo, descuento = 10) no se considera “fuera de rango” según la regla estricta “> límite superior”.
- No se incluyó una conclusión general porque no se pudieron verificar sus cifras.

## Sobre los datos

- El archivo estaba en cp1252; se convirtió a UTF-8.
- Se ignoraron 2 fila(s) antes del encabezado (títulos o notas).
- Se ignoraron 1 fila(s) de notas al pie.
- Se excluyeron 1 fila(s) de 'Total'/'Subtotal' para no contar dos veces.
- Columna 'Descuento': tenía valores con '%'; se guardaron como número de porcentaje (12,5% → 12.5).

## Cómo se calculó

**q3**: Contar número de grupos de filas duplicadas

```sql
SELECT COUNT(*) AS total_grupos FROM (SELECT COUNT(*) FROM gastos GROUP BY fecha, rubro, proveedor, cuit, importe, descuento, observaciones HAVING COUNT(*) > 1) sub
```

**q4**: Cantidad de valores nulos por columna en gastos

```sql
SELECT count(*) FILTER (WHERE "fecha" IS NULL) AS "fecha", count(*) FILTER (WHERE "rubro" IS NULL) AS "rubro", count(*) FILTER (WHERE "proveedor" IS NULL) AS "proveedor", count(*) FILTER (WHERE "cuit" IS NULL) AS "cuit", count(*) FILTER (WHERE "importe" IS NULL) AS "importe", count(*) FILTER (WHERE "descuento" IS NULL) AS "descuento", count(*) FILTER (WHERE "observaciones" IS NULL) AS "observaciones" FROM "gastos"
```

**q5**: Filas de gastos con algún valor nulo

```sql
SELECT *, count(*) OVER () AS filas_con_nulos FROM "gastos" WHERE "fecha" IS NULL OR "rubro" IS NULL OR "proveedor" IS NULL OR "cuit" IS NULL OR "importe" IS NULL OR "descuento" IS NULL OR "observaciones" IS NULL LIMIT 20
```

**q6**: Filas de gastos con algún valor negativo

```sql
SELECT *, count(*) OVER () AS filas_con_negativos FROM "gastos" WHERE "importe" < 0 OR "descuento" < 0 LIMIT 20
```

**q7**: Límites de Tukey (3·IQR) de cada columna numérica de gastos

```sql
SELECT 'importe' AS columna, q1, q3, q3 - q1 AS iqr, q1 - 3 * (q3 - q1) AS limite_inferior, q3 + 3 * (q3 - q1) AS limite_superior FROM (SELECT quantile_cont("importe", 0.25) AS q1, quantile_cont("importe", 0.75) AS q3 FROM "gastos") UNION ALL SELECT 'descuento' AS columna, q1, q3, q3 - q1 AS iqr, q1 - 3 * (q3 - q1) AS limite_inferior, q3 + 3 * (q3 - q1) AS limite_superior FROM (SELECT quantile_cont("descuento", 0.25) AS q1, quantile_cont("descuento", 0.75) AS q3 FROM "gastos")
```

**q8**: Filas de gastos fuera de los límites de Tukey (3·IQR)

```sql
SELECT t.*, trim(CASE WHEN ("importe__q3" > "importe__q1" AND (t."importe" < "importe__q1" - 3 * ("importe__q3" - "importe__q1") OR t."importe" > "importe__q3" + 3 * ("importe__q3" - "importe__q1"))) THEN 'importe ' ELSE '' END || CASE WHEN ("descuento__q3" > "descuento__q1" AND (t."descuento" < "descuento__q1" - 3 * ("descuento__q3" - "descuento__q1") OR t."descuento" > "descuento__q3" + 3 * ("descuento__q3" - "descuento__q1"))) THEN 'descuento ' ELSE '' END) AS columnas_fuera_de_rango, count(*) OVER () AS filas_extremas FROM "gastos" AS t, (SELECT quantile_cont("importe", 0.25) AS "importe__q1", quantile_cont("importe", 0.75) AS "importe__q3", quantile_cont("descuento", 0.25) AS "descuento__q1", quantile_cont("descuento", 0.75) AS "descuento__q3" FROM "gastos") AS l WHERE ("importe__q3" > "importe__q1" AND (t."importe" < "importe__q1" - 3 * ("importe__q3" - "importe__q1") OR t."importe" > "importe__q3" + 3 * ("importe__q3" - "importe__q1"))) OR ("descuento__q3" > "descuento__q1" AND (t."descuento" < "descuento__q1" - 3 * ("descuento__q3" - "descuento__q1") OR t."descuento" > "descuento__q3" + 3 * ("descuento__q3" - "descuento__q1"))) LIMIT 20
```
