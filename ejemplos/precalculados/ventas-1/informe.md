# ¿Cómo evolucionaron las ventas mes a mes?

En 2025 las ventas mostraron una marcada volatilidad, con un pico de 3 918 346,11 en junio y el nivel más bajo de 2 021 093,74 en octubre. Los cambios mensuales oscilaron entre una caída del ‑15,46 % (abril) y un aumento del 30,13 % (noviembre). Tras la fuerte subida de junio a julio (‑17,33 %), la tendencia se estabilizó con variaciones modestamente positivas en los últimos meses, culminando en un crecimiento del 15,21 % en diciembre. En conjunto, el año terminó con un nivel de ventas superior al inicio (3 030 087,95 vs 2 923 000,00), evidenciando una recuperación tras la caída de otoño.

## ¿Cuál fue el importe total de ventas por cada mes del año 2025?

Importe total de ventas por cada mes del año 2025:

| mes | importe total |
|-----|---------------|
| 2025‑01‑01 | 2 923 000,00 |
| 2025‑02‑01 | 2 920 050,00 |
| 2025‑03‑01 | 2 923 840,40 |
| 2025‑04‑01 | 2 471 748,54 |
| 2025‑05‑01 | 3 159 303,16 |
| 2025‑06‑01 | 3 918 346,11 |
| 2025‑07‑01 | 3 239 463,99 |
| 2025‑08‑01 | 3 345 256,97 |
| 2025‑09‑01 | 2 509 471,37 |
| 2025‑10‑01 | 2 021 093,74 |
| 2025‑11‑01 | 2 630 044,32 |
| 2025‑12‑01 | 3 030 087,95 |

![Importe total de ventas por mes 2025](grafico_1.png)

## ¿Cuál fue el porcentaje de variación del importe total de ventas mes a mes?

El porcentaje de variación del importe total de ventas mes a mes fue:

| mes | importe total | variación % |
|-----|---------------|------------|
| 2025‑01‑01 | 2 923 000,00 | – |
| 2025‑02‑01 | 2 920 050,00 | -0,10 % |
| 2025‑03‑01 | 2 923 840,40 | 0,13 % |
| 2025‑04‑01 | 2 471 748,54 | -15,46 % |
| 2025‑05‑01 | 3 159 303,16 | 27,82 % |
| 2025‑06‑01 | 3 918 346,11 | 24,03 % |
| 2025‑07‑01 | 3 239 463,99 | -17,33 % |
| 2025‑08‑01 | 3 345 256,97 | 3,27 % |
| 2025‑09‑01 | 2 509 471,37 | -24,98 % |
| 2025‑10‑01 | 2 021 093,74 | -19,46 % |
| 2025‑11‑01 | 2 630 044,32 | 30,13 % |
| 2025‑12‑01 | 3 030 087,95 | 15,21 % |

![Variación % mes a mes](grafico_2.png)

## Advertencias

- Los importes incluyen tanto ventas positivas como negativas (por ejemplo, devoluciones) porque se suman tal como aparecen en la columna `importe`.
- No se aplicó ningún filtro adicional; se consideraron todas las filas de la tabla `ventas_2025`.
- En enero no hay mes anterior, por lo que la variación se muestra como “–”.

## Sobre los datos

- El archivo estaba en cp1252; se convirtió a UTF-8.
- Se ignoraron 2 fila(s) antes del encabezado (títulos o notas).
- Se ignoraron 1 fila(s) de notas al pie.
- Se excluyeron 1 fila(s) de 'Total'/'Subtotal' para no contar dos veces.
- Columna 'Descuento': tenía valores con '%'; se guardaron como número de porcentaje (12,5% → 12.5).

## Cómo se calculó

**q1**: Calcular el importe total de ventas por cada mes del año 2025

Agrupa todas las filas del año 2025 por mes de la fecha y suma el importe de cada grupo.

Resultado (primeras 5 filas de 12):

| mes | total_importe |
| --- | --- |
| 2025-01-01T00:00:00 | 2.923.000 |
| 2025-02-01T00:00:00 | 2.920.050 |
| 2025-03-01T00:00:00 | 2.923.840,40 |
| 2025-04-01T00:00:00 | 2.471.748,54 |
| 2025-05-01T00:00:00 | 3.159.303,16 |

```sql
SELECT DATE_TRUNC('month', fecha) AS mes, SUM(importe) AS total_importe FROM ventas_2025 GROUP BY mes ORDER BY mes
```

**q2**: Calcular el importe total de ventas por mes y la variación porcentual respecto al mes anterior

Agrupa todas las filas por el año y mes de la fecha, suma el importe de cada grupo y luego, para cada mes a partir del segundo, calcula la diferencia respecto al mes anterior dividido por el importe del mes anterior y lo multiplica por 100. El resultado muestra el mes, el total y la variación porcentual.

Resultado (primeras 5 filas de 12):

| mes | importe_total | variacion_pct |
| --- | --- | --- |
| 2025-01-01T00:00:00 | 2.923.000 | (vacío) |
| 2025-02-01T00:00:00 | 2.920.050 | -0,10 |
| 2025-03-01T00:00:00 | 2.923.840,40 | 0,13 |
| 2025-04-01T00:00:00 | 2.471.748,54 | -15,46 |
| 2025-05-01T00:00:00 | 3.159.303,16 | 27,82 |

```sql
SELECT DATE_TRUNC('month', fecha) AS mes,
       SUM(importe) AS importe_total,
       CASE WHEN LAG(SUM(importe)) OVER (ORDER BY DATE_TRUNC('month', fecha)) IS NULL THEN NULL
            ELSE (SUM(importe) - LAG(SUM(importe)) OVER (ORDER BY DATE_TRUNC('month', fecha))) / LAG(SUM(importe)) OVER (ORDER BY DATE_TRUNC('month', fecha)) * 100
       END AS variacion_pct
FROM ventas_2025
GROUP BY DATE_TRUNC('month', fecha)
ORDER BY mes
```
