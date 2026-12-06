# ¿Cómo evolucionaron los patentamientos por año?

Evolución de los patentamientos por año (suma de `cantidad_inscripciones_iniciales`):

| año | total patentamientos |
|-----|----------------------|
| 2000 | 352 811 |
| 2001 | 206 653 |
| 2002 | 101 231 |
| 2003 | 146 047 |
| 2004 | 292 479 |
| 2005 | 389 234 |
| 2006 | 452 582 |
| 2007 | 572 841 |
| 2008 | 615 256 |
| 2009 | 516 799 |
| 2010 | 665 552 |
| 2011 | 860 820 |
| 2012 | 845 562 |
| 2013 | 963 598 |
| 2014 | 689 595 |
| 2015 | 658 535 |
| 2016 | 712 194 |
| 2017 | 903 405 |
| 2018 | 805 526 |
| 2019 | 461 944 |
| 2020 | 343 914 |
| 2021 | 384 007 |
| 2022 | 410 378 |
| 2023 | 452 091 |
| 2024 | 416 532 |
| 2025 | 615 138 |
| 2026* | 524 952 |

![Evolución de los patentamientos por año](grafico_1.png)

## Advertencias

- El año 2026 está incompleto porque solo se registraron datos hasta noviembre; el total de ese año puede crecer al cerrar diciembre.

## Cómo se calculó

**q1**: Calcular el total de patentamientos por año

Agrupa todas las filas por año de inscripción y suma la cantidad de inscripciones de cada grupo.

Resultado (primeras 5 filas de 27):

| anio | total_patentes |
| --- | --- |
| 2000 | 352.811 |
| 2001 | 206.653 |
| 2002 | 101.231 |
| 2003 | 146.047 |
| 2004 | 292.479 |

```sql
SELECT anio_inscripcion_inicial AS anio, SUM(cantidad_inscripciones_iniciales) AS total_patentes FROM patentamientos_2000_2026 GROUP BY anio_inscripcion_inicial ORDER BY anio
```
