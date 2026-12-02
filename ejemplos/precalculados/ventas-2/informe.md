# ¿Qué producto creció más en el segundo semestre?

El producto que tuvo mayor aumento de importe entre el primer y segundo semestre de 2025 es **Auriculares**, con un incremento de 3 447 925,39.

## Advertencias

- El cálculo se basa en la suma del campo importe por producto en cada semestre.
- No se consideraron posibles devoluciones o ajustes fuera del rango de fechas.

## Sobre los datos

- El archivo estaba en cp1252; se convirtió a UTF-8.
- Se ignoraron 2 fila(s) antes del encabezado (títulos o notas).
- Se ignoraron 1 fila(s) de notas al pie.
- Se excluyeron 1 fila(s) de 'Total'/'Subtotal' para no contar dos veces.
- Columna 'Descuento': tenía valores con '%'; se guardaron como número de porcentaje (12,5% → 12.5).

## Cómo se calculó

**q3**: Calculate increase per product

```sql
SELECT p.producto,
       p.importe_h1,
       s.importe_h2,
       (s.importe_h2 - p.importe_h1) AS aumento
FROM (
    SELECT producto, SUM(importe) AS importe_h1
    FROM ventas_2025
    WHERE fecha BETWEEN '2025-01-01' AND '2025-06-30'
    GROUP BY producto
) p
JOIN (
    SELECT producto, SUM(importe) AS importe_h2
    FROM ventas_2025
    WHERE fecha BETWEEN '2025-07-01' AND '2025-12-31'
    GROUP BY producto
) s USING (producto)
ORDER BY aumento DESC
LIMIT 1
```
