# ¿En qué barrios es más caro el metro cuadrado en dólares?

**Precio medio por metro cuadrado en dólares (USD) de cada barrio**  

Filas con precio medio por metro cuadrado en dólares por barrio:
| Barrio | Precio medio USD / m² |
|--------|----------------------|
| PUERTO MADERO | 5 370,70 USD /m² |
| RECOLETA | 3 998,75 USD /m² |
| BELGRANO | 3 953,10 USD /m² |
| RETIRO | 3 887,37 USD /m² |
| PALERMO | 3 858,51 USD /m² |
| NUÑEZ | 3 646,63 USD /m² |
| VILLA URQUIZA | 3 341,83 USD /m² |
| VILLA SOLDATI | 3 085,67 USD /m² |
| SAN NICOLAS | 3 081,69 USD /m² |
| COLEGIALES | 3 070,55 USD /m² |
| VILLA CRESPO | 3 056,74 USD /m² |
| VILLA ORTUZAR | 2 923,20 USD /m² |
| VILLA DEVOTO NORTE | 2 869,35 USD /m² |
| CABALLITO | 2 861,78 USD /m² |
| COGHLAN | 2 815,51 USD /m² |
| SAAVEDRA | 2 645,85 USD /m² |
| VILLA SANTA RITA | 2 599,51 USD /m² |
| FLORES NORTE | 2 520,58 USD /m² |
| ALMAGRO | 2 474,74 USD /m² |
| VILLA LURO | 2 471,83 USD /m² |
| VILLA DEVOTO SUR | 2 436,73 USD /m² |
| BALVANERA | 2 318,05 USD /m² |
| SAN TELMO | 2 290,84 USD /m² |
| VILLA PUEYRREDON | 2 249,32 USD /m² |
| CHACARITA | 2 229,68 USD /m² |
| PATERNAL | 2 195,44 USD /m² |
| VILLA DEL PARQUE | 2 176,97 USD /m² |
| MONTE CASTRO | 2 170,96 USD /m² |
| LINIERS | 2 150,18 USD /m² |
| BARRACAS ESTE | 2 136,62 USD /m² |
| FLORESTA | 2 101,68 USD /m² |
| AGRONOMIA | 2 091,19 USD /m² |
| VILLA REAL | 2 022,79 USD /m² |
| VILLA GRAL. MITRE | 1 986,77 USD /m² |
| VILLA RIACHUELO | 1 895,81 USD /m² |
| SAN CRISTOBAL | 1 786,18 USD /m² |
| PARQUE PATRICIOS | 1 721,27 USD /m² |
| PARQUE CHACABUCO | 1 719,78 USD /m² |
| VELEZ SARSFIELD | 1 710,66 USD /m² |
| CONSTITUCION | 1 699,01 USD /m² |
| BOEDO | 1 661,17 USD /m² |
| MONTSERRAT | 1 660,17 USD /m² |
| MATADEROS | 1 649,08 USD /m² |
| VERSALLES | 1 596,00 USD /m² |
| PARQUE CHAS | 1 557,90 USD /m² |
| PARQUE AVELLANEDA | 1 464,17 USD /m² |
| NUEVA POMPEYA | 1 413,60 USD /m² |
| FLORES SUR | 1 323,71 USD /m² |
| BOCA | 1 291,22 USD /m² |
| VILLA LUGANO | 1 189,75 USD /m² |

**Número total de barrios**: 50

![Precio medio por metro cuadrado en dólares de cada barrio (primeros 20)](grafico_1.png)

## Advertencias

- El precio medio se calculó como el promedio simple de la columna `usdm2` (precio en dólares por metro cuadrado) para cada barrio, sin ponderar por la cantidad de propiedades ni su superficie.
- No hay valores nulos en `usdm2`, por lo que todas las filas se incluyeron en el cálculo.

## Cómo se calculó

**q1**: Calcular el precio medio por metro cuadrado en dólares para cada barrio

Agrupa todas las filas por barrio y calcula el promedio del valor del precio por metro cuadrado en dólares. Cada barrio aparece una vez con su promedio.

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

**q2**: Obtener el número de barrios distintos

Cuenta cuántos barrios distintos hay en la tabla.

Resultado:

| total_barrios |
| --- |
| 50 |

```sql
SELECT COUNT(DISTINCT barrios) AS total_barrios FROM locales_en_venta_2020
```
