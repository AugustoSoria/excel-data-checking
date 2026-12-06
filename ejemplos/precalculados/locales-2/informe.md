# ¿En qué barrios es más caro el metro cuadrado en dólares?

Precio medio por metro cuadrado en dólares de cada barrio (ordenado de mayor a menor) :

| Barrio | Precio medio $/m² |
|--------|-------------------|
| PUERTO MADERO | 5 370,70 USD |
| RECOLETA | 3 998,75 USD |
| BELGRANO | 3 953,10 USD |
| RETIRO | 3 887,37 USD |
| PALERMO | 3 858,51 USD |
| NUÑEZ | 3 646,63 USD |
| VILLA URQUIZA | 3 341,83 USD |
| VILLA SOLDATI | 3 085,67 USD |
| SAN NICOLAS | 3 081,69 USD |
| COLEGIALES | 3 070,55 USD |
| VILLA CRESPO | 3 056,74 USD |
| VILLA ORTUZAR | 2 923,20 USD |
| VILLA DEVOTO NORTE | 2 869,35 USD |
| CABALLITO | 2 861,78 USD |
| COGHLAN | 2 815,51 USD |
| SAAVEDRA | 2 645,85 USD |
| VILLA SANTA RITA | 2 599,51 USD |
| FLORES NORTE | 2 520,58 USD |
| ALMAGRO | 2 474,74 USD |
| VILLA LURO | 2 471,83 USD |
| VILLA DEVOTO SUR | 2 436,73 USD |
| BALVANERA | 2 318,05 USD |
| SAN TELMO | 2 290,84 USD |
| VILLA PUEYRREDON | 2 249,32 USD |
| CHACARITA | 2 229,68 USD |
| PATERNAL | 2 195,44 USD |
| VILLA DEL PARQUE | 2 176,97 USD |
| MONTE CASTRO | 2 170,96 USD |
| LINIERS | 2 150,18 USD |
| BARRACAS ESTE | 2 136,62 USD |
| FLORESTA | 2 101,68 USD |
| AGRONOMIA | 2 091,19 USD |
| VILLA REAL | 2 022,79 USD |
| VILLA GRAL. MITRE | 1 986,77 USD |
| VILLA RIACHUELO | 1 895,81 USD |
| SAN CRISTOBAL | 1 786,18 USD |
| PARQUE PATRICIOS | 1 721,27 USD |
| PARQUE CHACABUCO | 1 719,78 USD |
| VELEZ SARSFIELD | 1 710,66 USD |
| CONSTITUCION | 1 699,01 USD |
| BOEDO | 1 661,17 USD |
| MONTSERRAT | 1 660,17 USD |
| MATADEROS | 1 649,08 USD |
| VERSALLES | 1 596,00 USD |
| PARQUE CHAS | 1 557,90 USD |
| PARQUE AVELLANEDA | 1 464,17 USD |
| NUEVA POMPEYA | 1 413,60 USD |
| FLORES SUR | 1 323,71 USD |
| BOCA | 1 291,22 USD |
| VILLA LUGANO | 1 189,75 USD |

![Precio medio por metro cuadrado en dólares de los 20 barrios más caros](grafico_1.png)

## Advertencias

- La tabla muestra los 50 barrios con mayor precio medio porque la consulta está limitada a 50 filas; si existen más barrios en la tabla, sus precios medios no aparecen aquí.
- El cálculo se realizó tomando el promedio de la columna USDM2 (precio por m² en dólares) para cada barrio, sin aplicar filtros adicionales.
- Estos números no se pudieron verificar contra una consulta: 50.

## Cómo se calculó

**q1**: Calcular el precio medio por metro cuadrado en dólares para cada barrio

Agrupa todas las filas por barrio y calcula el promedio del valor del precio por metro cuadrado en dólares. Cada barrio se toma tal cual y se saca el promedio de su columna USDM2.

Resultado (primeras 5 filas de 50):

| barrio | precio_m2_usd |
| --- | --- |
| PUERTO MADERO | 5370,70 |
| RECOLETA | 3998,75 |
| BELGRANO | 3953,10 |
| RETIRO | 3887,37 |
| PALERMO | 3858,51 |

```sql
SELECT barrios AS barrio, AVG(usdm2) AS precio_m2_usd FROM locales_en_venta_2020 GROUP BY barrios ORDER BY precio_m2_usd DESC
```
