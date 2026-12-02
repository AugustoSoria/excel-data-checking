# ¿Cuánto se gastó por rubro?

Se gastó por rubro de la siguiente manera:

- Librería: 15 755,5
- Limpieza: 17 250,0
- Servicios: 64 110,85
- Viáticos: 2 750,0 (esto incluye el reintegro de –1 500)
- Mantenimiento: 27 600,0

![Gasto por rubro](grafico_1.png)

## Advertencias

- Los importes incluyen tanto valores positivos como negativos; el valor de –1 500 corresponde al registro de Viáticos con observación “reintegro”. Si se desea excluir los importes negativos, habría que filtrar esos registros.

## Sobre los datos

- El archivo estaba en cp1252; se convirtió a UTF-8.
- Se ignoraron 2 fila(s) antes del encabezado (títulos o notas).
- Se ignoraron 1 fila(s) de notas al pie.
- Se excluyeron 1 fila(s) de 'Total'/'Subtotal' para no contar dos veces.
- Columna 'Descuento': tenía valores con '%'; se guardaron como número de porcentaje (12,5% → 12.5).

## Cómo se calculó

**q1**: Sumar importe por rubro

```sql
SELECT rubro, SUM(importe) AS total_gasto FROM gastos GROUP BY rubro
```

**q2**: Obtener importe del registro de Viáticos con observaciones 'reintegro'

```sql
SELECT importe FROM gastos WHERE rubro='Viáticos' AND observaciones='reintegro'
```
