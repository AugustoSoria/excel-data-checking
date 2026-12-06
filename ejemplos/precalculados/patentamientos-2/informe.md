# ¿Qué provincias tuvieron más patentamientos en 2025?

Las provincias con mayor número de patentamientos en 2025 fueron:

| Provincia | Patentamientos en 2025 |
|-----------|------------------------|
| Buenos Aires | 173 191 |
| Ciudad Autónoma de Bs.As. | 112 941 |
| Córdoba | 67 508 |
| Santa Fe | 56 619 |
| Mendoza | 25 282 |
| Neuquén | 18 129 |
| Tucumán | 16 360 |
| Entre Ríos | 15 069 |
| Salta | 13 911 |
| Corrientes | 13 253 |
| Chaco | 12 745 |
| Chubut | 12 598 |
| Río Negro | 10 823 |
| La Pampa | 7 934 |
| Jujuy | 7 500 |
| San Juan | 7 165 |
| Misiones | 7 137 |
| Santiago del Estero | 6 948 |
| Tierra del Fuego | 6 584 |
| San Luis | 5 799 |
| Santa Cruz | 5 408 |
| Catamarca | 4 860 |
| Formosa | 4 115 |
| La Rioja | 3 259 |

![Patentamientos en 2025 por provincia (top 20)](grafico_1.png)

## Advertencias

- Los datos corresponden a todas las filas registradas para el año 2025; el mes de diciembre de 2025 está completo, por lo que no hay periodos parciales que afecten este total.
- No se dispone de información adicional (por ejemplo, tipos de vehículo) que pudiera desglosar aún más estos totales.

## Cómo se calculó

**q1**: Obtener la suma de patentamientos por provincia en 2025

Filtra las filas del año 2025, agrupa por provincia y suma la cantidad de inscripciones, luego ordena de mayor a menor.

Resultado (primeras 5 filas de 24):

| provincia | total_patentes |
| --- | --- |
| Buenos Aires | 173.191 |
| Ciudad Autónoma de Bs.As. | 112.941 |
| Córdoba | 67.508 |
| Santa Fe | 56.619 |
| Mendoza | 25.282 |

```sql
SELECT provincia_inscripcion_inicial AS provincia, SUM(cantidad_inscripciones_iniciales) AS total_patentes
FROM patentamientos_2000_2026
WHERE anio_inscripcion_inicial = 2025
GROUP BY provincia_inscripcion_inicial
ORDER BY total_patentes DESC
```
