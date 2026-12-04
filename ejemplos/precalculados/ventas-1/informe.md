# ¿Cómo evolucionaron las ventas mes a mes?

## ¿Cuál fue el importe total de ventas por cada mes del año 2025?

El importe total de ventas por cada mes del año 2025, según la suma de la columna **importe** para cada mes, es:

- Enero: 2 923 000,00  
- Febrero: 2 920 050,00  
- Marzo: 2 923 840,40  
- Abril: 2 471 748,54  
- Mayo: 3 159 303,16  
- Junio: 3 918 346,11  
- Julio: 3 239 463,99  
- Agosto: 3 345 256,97  
- Septiembre: 2 509 471,37  
- Octubre: 2 021 093,74  
- Noviembre: 2 630 044,32  
- Diciembre: 3 030 087,95

![Importe total de ventas por mes 2025](grafico_1.png)

## ¿Cuál fue el porcentaje de variación del importe total de ventas mes a mes?

**Variación porcentual del importe total de ventas mes a mes (2025)**  

| Mes | Importe total | Variación respecto al mes anterior |
|-----|---------------|------------------------------------|
| 2025‑01 | 2 923 000,00 | – |
| 2025‑02 | 2 920 050,00 | **‑0,10 %** |
| 2025‑03 | 2 923 840,40 | **+0,13 %** |
| 2025‑04 | 2 471 748,54 | **‑15,46 %** |
| 2025‑05 | 3 159 303,16 | **+27,82 %** |
| 2025‑06 | 3 918 346,11 | **+24,03 %** |
| 2025‑07 | 3 239 463,99 | **‑17,33 %** |
| 2025‑08 | 3 345 256,97 | **+3,27 %** |
| 2025‑09 | 2 509 471,37 | **‑24,98 %** |
| 2025‑10 | 2 021 093,74 | **‑19,46 %** |
| 2025‑11 | 2 630 044,32 | **+30,13 %** |
| 2025‑12 | 3 030 087,95 | **+15,21 %** |

![Variación porcentual mes a mes 2025](grafico_2.png)

## Advertencias

- Los importes incluyen tanto valores positivos como negativos (por ejemplo, devoluciones), ya que no se aplicó ningún filtro sobre la columna `importe`. Si se desea considerar solo ventas positivas, habría que volver a consultar con `WHERE importe >= 0`.
- En «¿Cuál fue el importe total de ventas por cada mes del año 2025?», estos números no se pudieron verificar contra una consulta: 0.
- La variación del primer mes (enero) no se puede calcular porque no hay mes anterior para comparar.
- Los importes y porcentajes provienen directamente de la suma del campo importe y del cálculo de variación realizado en la consulta SQL; no se aplicaron ajustes adicionales.
- No se incluyó una conclusión general porque no se pudieron verificar sus cifras.

## Sobre los datos

- El archivo estaba en cp1252; se convirtió a UTF-8.
- Se ignoraron 2 fila(s) antes del encabezado (títulos o notas).
- Se ignoraron 1 fila(s) de notas al pie.
- Se excluyeron 1 fila(s) de 'Total'/'Subtotal' para no contar dos veces.
- Columna 'Descuento': tenía valores con '%'; se guardaron como número de porcentaje (12,5% → 12.5).

## Cómo se calculó

**q1**: Calcular el importe total de ventas por cada mes del año 2025

Se toman todas las filas del año 2025, se agrupa por mes de la fecha y se suman los importes de cada grupo.

Resultado (primeras 5 filas de 12):

| mes | total_importe |
| --- | --- |
| 2025-01-01T00:00:00 | 2.923.000 |
| 2025-02-01T00:00:00 | 2.920.050 |
| 2025-03-01T00:00:00 | 2.923.840,40 |
| 2025-04-01T00:00:00 | 2.471.748,54 |
| 2025-05-01T00:00:00 | 3.159.303,16 |

```sql
SELECT DATE_TRUNC('month', fecha) AS mes, SUM(importe) AS total_importe
FROM ventas_2025
GROUP BY mes
ORDER BY mes
```

**q3**: Calcular el importe total por mes y la variación porcentual respecto al mes anterior

Se agrupan las filas por año y mes de la fecha, se suma el importe de cada grupo y se compara con el mes anterior para obtener la variación porcentual

Resultado (primeras 5 filas de 12):

| mes | total_importe | total_anterior | variacion_pct |
| --- | --- | --- | --- |
| 2025-01 | 2.923.000 | (vacío) | (vacío) |
| 2025-02 | 2.920.050 | 2.923.000 | -0,10 |
| 2025-03 | 2.923.840,40 | 2.920.050 | 0,13 |
| 2025-04 | 2.471.748,54 | 2.923.840,40 | -15,46 |
| 2025-05 | 3.159.303,16 | 2.471.748,54 | 27,82 |

```sql
SELECT strftime(fecha, '%Y-%m') AS mes,
       SUM(importe) AS total_importe,
       LAG(SUM(importe)) OVER (ORDER BY strftime(fecha, '%Y-%m')) AS total_anterior,
       CASE WHEN LAG(SUM(importe)) OVER (ORDER BY strftime(fecha, '%Y-%m')) IS NULL THEN NULL
            ELSE (SUM(importe) - LAG(SUM(importe)) OVER (ORDER BY strftime(fecha, '%Y-%m'))) / LAG(SUM(importe)) OVER (ORDER BY strftime(fecha, '%Y-%m')) * 100
       END AS variacion_pct
FROM ventas_2025
GROUP BY strftime(fecha, '%Y-%m')
ORDER BY mes
```
