# ¿Cuánto se gastó por rubro?

Se gastó el siguiente total por cada rubro:

| Rubro | Total gastado |
|-------|---------------|
| Librería | 15 755,5 |
| Limpieza | 17 250,0 |
| Mantenimiento | 27 600,0 |
| Servicios | 64 110,85 |
| Viáticos | 2 750,0 |

![Gasto por rubro](grafico_1.png)

## Advertencias

- El importe incluye tanto valores positivos como negativos (por ejemplo, el reintegro de –1500 en Viáticos).
- No se aplicó el descuento al importe; el total corresponde a la suma directa de la columna Importe.
- Estos números no se pudieron verificar contra una consulta: 1500.

## Sobre los datos

- El archivo estaba en cp1252; se convirtió a UTF-8.
- Se ignoraron 2 fila(s) antes del encabezado (títulos o notas).
- Se ignoraron 1 fila(s) de notas al pie.
- Se excluyeron 1 fila(s) de 'Total'/'Subtotal' para no contar dos veces.
- Columna 'Descuento': tenía valores con '%'; se guardaron como número de porcentaje (12,5% → 12.5).

## Cómo se calculó

**q1**: Calcular el total gastado por cada rubro

Se suman los importes de todas las filas, agrupando por rubro.

Resultado:

| rubro | total_gastado |
| --- | --- |
| Librería | 15.755,50 |
| Limpieza | 17.250 |
| Mantenimiento | 27.600 |
| Servicios | 64.110,85 |
| Viáticos | 2750 |

```sql
SELECT rubro, SUM(importe) AS total_gastado FROM gastos GROUP BY rubro ORDER BY rubro
```
