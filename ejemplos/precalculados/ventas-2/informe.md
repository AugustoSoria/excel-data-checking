# ¿Qué producto creció más en el segundo semestre?

El producto que tuvo mayor aumento de importe entre el segundo semestre y el primero es **Auriculares**, con un incremento de **3 447 925,39**.

Los periodos comparados son el primer semestre (del **1 de enero** al **30 de junio**) y el segundo semestre (del **1 de julio** al **30 de diciembre**) del año 2025, según las fechas mínimas y máximas de la tabla.

![Aumento de importe por producto](grafico_1.png)

## Advertencias

- El cálculo se realizó sumando todos los importes de cada producto en cada semestre y restando el total del primer semestre al del segundo semestre; los importes negativos (por devoluciones, descuentos u otros ajustes) ya están incluidos en esas sumas.
- Estos números no se pudieron verificar contra una consulta: 1, 30.

## Sobre los datos

- El archivo estaba en cp1252; se convirtió a UTF-8.
- Se ignoraron 2 fila(s) antes del encabezado (títulos o notas).
- Se ignoraron 1 fila(s) de notas al pie.
- Se excluyeron 1 fila(s) de 'Total'/'Subtotal' para no contar dos veces.
- Columna 'Descuento': tenía valores con '%'; se guardaron como número de porcentaje (12,5% → 12.5).

## Cómo se calculó

**q2**: Calcular el aumento de importe entre el segundo y primer semestre por producto.

Se resta el importe del primer semestre al del segundo semestre para cada producto.

Resultado:

| producto | aumento |
| --- | --- |
| Ventilador | -1.879.793,33 |
| Estufa | 1.674.724,52 |
| Parlante | -2.480.687,64 |
| Licuadora | -2.303.038,81 |
| Auriculares | 3.447.925,39 |

```sql
SELECT producto,
       (SUM(CASE WHEN fecha >= DATE '2025-07-01' THEN importe ELSE 0 END) -
        SUM(CASE WHEN fecha <= DATE '2025-06-30' THEN importe ELSE 0 END)) AS aumento
FROM ventas_2025
GROUP BY producto
```

**q3**: Obtener la fecha mínima y máxima del conjunto de datos.

Se obtienen las fechas mínima y máxima de la tabla para confirmar el rango del año.

Resultado:

| fecha_min | fecha_max |
| --- | --- |
| 2025-01-01 | 2025-12-30 |

```sql
SELECT MIN(fecha) AS fecha_min, MAX(fecha) AS fecha_max FROM ventas_2025
```
