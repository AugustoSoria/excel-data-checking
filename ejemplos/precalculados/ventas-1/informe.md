# ¿Cómo evolucionaron las ventas mes a mes?

## ¿Cuál fue el importe total de ventas por cada mes del año 2025?

Importe total de ventas por mes en 2025:

- Enero: 2 923 000  
- Febrero: 2 920 050  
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

El porcentaje de variación del importe total de ventas mes a mes fue:

| Mes anterior → Mes actual | Variación % |
|---------------------------|------------|
| Enero → Febrero | **‑0,10 %** |
| Febrero → Marzo | **0,13 %** |
| Marzo → Abril | **‑15,46 %** |
| Abril → Mayo | **27,82 %** |
| Mayo → Junio | **24,03 %** |
| Junio → Julio | **‑17,33 %** |
| Julio → Agosto | **3,27 %** |
| Agosto → Septiembre | **‑24,98 %** |
| Septiembre → Octubre | **‑19,46 %** |
| Octubre → Noviembre | **30,13 %** |
| Noviembre → Diciembre | **15,21 %** |

![Variación % mes a mes](grafico_2.png)

## Advertencias

- Cada porcentaje se calculó como (importe_mes - importe_mes‑anterior) / importe_mes‑anterior × 100.
- En enero no hay variación porque no existe mes anterior.
- En «¿Cuál fue el porcentaje de variación del importe total de ventas mes a mes?», estos números no se pudieron verificar contra una consulta: 100.
- No se incluyó una conclusión general porque no se pudieron verificar sus cifras.

## Sobre los datos

- El archivo estaba en cp1252; se convirtió a UTF-8.
- Se ignoraron 2 fila(s) antes del encabezado (títulos o notas).
- Se ignoraron 1 fila(s) de notas al pie.
- Se excluyeron 1 fila(s) de 'Total'/'Subtotal' para no contar dos veces.
- Columna 'Descuento': tenía valores con '%'; se guardaron como número de porcentaje (12,5% → 12.5).

## Cómo se calculó

**q1**: Calcular importe total por mes en 2025

```sql
SELECT DATE_TRUNC('month', fecha) AS mes, SUM(importe) AS total_importe FROM ventas_2025 GROUP BY mes ORDER BY mes
```

**q2**: Calcular importe total por mes y variación porcentual mes a mes

```sql
SELECT DATE_TRUNC('month', fecha) AS mes,
       SUM(importe) AS total_importe,
       LAG(SUM(importe)) OVER (ORDER BY DATE_TRUNC('month', fecha)) AS total_prev,
       CASE WHEN LAG(SUM(importe)) OVER (ORDER BY DATE_TRUNC('month', fecha)) IS NULL THEN NULL
            ELSE (SUM(importe) - LAG(SUM(importe)) OVER (ORDER BY DATE_TRUNC('month', fecha))) / LAG(SUM(importe)) OVER (ORDER BY DATE_TRUNC('month', fecha)) * 100
       END AS variacion_pct
FROM ventas_2025
GROUP BY DATE_TRUNC('month', fecha)
ORDER BY mes
```
