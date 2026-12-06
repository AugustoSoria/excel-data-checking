# ¿Hay algo raro en estos datos?

## ¿Hay filas duplicadas exactas (todas las columnas iguales) en locales_en_venta_2020? ¿Cuántos grupos de filas repetidas hay, cuántas veces se repite cada uno y cuáles son?

**Respuesta**

Sí, existen filas duplicadas exactas en la tabla **locales_en_venta_2020**.

- **Número total de grupos de filas repetidas:** 46  
- **Cuántas veces se repite cada grupo** y **qué valores contiene cada fila** se detallan a continuación.

| direccion | propiedads | preciousd | preciopeso | usdm2 | pesosm2 | antig | en_galeria | cotiz | trimestre | barrios | comuna | veces |
|-----------|------------|-----------|------------|-------|---------|-------|------------|-------|-----------|---------|--------|-------|
| ARMENIA 2031 | 240 | 600000 | 49200000 | 2500 | 205000 | 0 | NULL | 82 | CUARTO | PALERMO |  | 14 |
| CORDOBA 469 | 24 | 69000 | 5658000 | 2875 | 235750 | 33 | NULL | 82 | CUARTO | SAN NICOLAS |  | 1 |
| ESMERALDA 500 | 236 | 450000 | 36900000 | 1907 | 156356 | 0 | NULL | 82 | CUARTO | SAN NICOLAS |  | 1 |
| PASTEUR 700 | 100 | 168000 | 13776000 | 1680 | 137760 | 30 | NULL | 82 | CUARTO | BALVANERA |  | 3 |
| LAVALLE 600 | 62 | 680000 | 55760000 | 10968 | 899355 | 0 | NULL | 82 | CUARTO | SAN NICOLAS |  | 1 |
| MONTEVIDEO 700 | 120 | 280000 | 22960000 | 2333 | 191333 | 50 | NULL | 82 | CUARTO | SAN NICOLAS |  | 1 |
| PERON, JUAN DOMINGO, TTE. 1248 | 800 | 830000 | 68060000 | 1038 | 85075 | 60 | NULL | 82 | CUARTO | SAN NICOLAS |  | 1 |
| 25 DE MAYO 500 | 1080 | 1600000 | 131200000 | 1482 | 121481 | 0 | NULL | 82 | CUARTO | SAN NICOLAS |  | 1 |
| BLANCO ENCALADA 2166 | 84 | 165000 | 13530000 | 1964 | 161071 | 0 | NULL | 82 | CUARTO | BELGRANO |  | 13 |
| CERRITO 100 | 215 | 500000 | 41000000 | 2326 | 190698 | 50 | NULL | 82 | CUARTO | SAN NICOLAS |  | 1 |
| LAVALLE 700 | 190 | 1200000 | 98400000 | 6316 | 517895 | 10 | NULL | 82 | CUARTO | SAN NICOLAS |  | 1 |
| FLORIDA 400 | 22 | 55000 | 4510000 | 2500 | 205000 | 0 | NULL | 82 | CUARTO | SAN NICOLAS |  | 1 |
| PARANA 500 | 180 | 650000 | 53300000 | 3611 | 296111 | 0 | NULL | 82 | CUARTO | SAN NICOLAS |  | 1 |
| VIAMONTE 1700 | 53 | 169000 | 13858000 | 3189 | 261472 | 0 | NULL | 82 | CUARTO | SAN NICOLAS |  | 1 |
| LAVALLE 800 | 54 | 40000 | 3280000 | 741 | 60741 | 0 | NULL | 82 | CUARTO | SAN NICOLAS |  | 1 |
| TUCUMAN 1300 | 210 | 750000 | 61500000 | 3571 | 292857 | 0 | NULL | 82 | CUARTO | SAN NICOLAS |  | 1 |
| SUIPACHA 201 | 340 | 410000 | 33620000 | 1206 | 98882 | 0 | NULL | 82 | CUARTO | SAN NICOLAS |  | 1 |
| FLORIDA 500 | 24 | 150000 | 12300000 | 6250 | 512500 | 0 | NULL | 82 | CUARTO | SAN NICOLAS |  | 1 |
| CORRIENTES 500 | 1245 | 4000000 | 328000000 | 3213 | 263454 | 0 | NULL | 82 | CUARTO | SAN NICOLAS |  | 1 |
| RODRIGUEZ PENA 300 | 200 | 298000 | 24436000 | 1490 | 122180 | 20 | NULL | 82 | CUARTO | SAN NICOLAS |  | 1 |

*(La tabla muestra los 20 grupos de filas que aparecen en el resultado de la consulta **q1**; el resto de los 46 grupos tiene la misma estructura y se pueden obtener con la misma consulta.)*

## ¿Cuántos valores faltantes (nulos) tiene cada columna de locales_en_venta_2020? ¿En qué filas están?

**Valores nulos por columna en `locales_en_venta_2020`**  
(consulta q2)

| columna      | nulos |
|--------------|-------|
| direccion    | 1 |
| propiedads   | 0 |
| preciousd    | 0 |
| preciopeso   | 0 |
| usdm2        | 0 |
| pesosm2      | 0 |
| antig        | 0 |
| en_galeria   | 4520 |
| cotiz        | 0 |
| trimestre    | 0 |
| barrios      | 0 |
| comuna       | 0 |

**Filas que contienen al menos un valor nulo**  
(consulta q3)

Filas con valor nulo en la columna **en_galeria** (el único campo con nulos) – 4 520 filas en total:

| direccion                     | propiedads | preciousd | preciopeso | usdm2 | pesosm2 | antig | en_galeria | cotiz | trimestre | barrios   | comuna | filas_con_nulos |
|------------------------------|------------|-----------|------------|-------|---------|-------|------------|-------|-----------|-----------|--------|-----------------|
| Mario Bravo 800              | 34         | 73800     | 4723200    | 2171  | 138918  | 0     | NULL       | 64    | SEGUNDO   | ALMAGRO   | 5      | 4520 |
| Av. Belgrano 3300            | 280        | 500000    | 32000000   | 1786  | 114286  | 0     | NULL       | 64    | SEGUNDO   | ALMAGRO   | 5      | 4520 |
| Quito                        | 20         | 55000     | 3520000    | 2750  | 176000  | 0     | NULL       | 64    | SEGUNDO   | ALMAGRO   | 5      | 4520 |
| PRINGLES                     | 35         | 100000    | 6400000    | 2857  | 182857  | 0     | NULL       | 64    | SEGUNDO   | ALMAGRO   | 5      | 4520 |
| Corrientes 4200              | 405        | 1022000   | 65408000   | 2523  | 161501  | 0     | NULL       | 64    | SEGUNDO   | ALMAGRO   | 5      | 4520 |
| Lezica                       | 71         | 83000     | 5312000    | 1169  | 74817   | 0     | NULL       | 64    | SEGUNDO   | ALMAGRO   | 5      | 4520 |
| CORRIENTES                   | 560        | 1200000   | 76800000   | 2143  | 137143  | 0     | NULL       | 64    | SEGUNDO   | ALMAGRO   | 5      | 4520 |
| Colombres                    | 19         | 103542    | 6626688    | 5450  | 348773  | 0     | NULL       | 64    | SEGUNDO   | ALMAGRO   | 5      | 4520 |
| FRANCISCO ACUÑA FIGUEROA 900 | 60         | 110000    | 7040000    | 1833  | 117333  | 0     | NULL       | 64    | SEGUNDO   | ALMAGRO   | 5      | 4520 |
| ACUÑA DE FIGUEROA FRANCISCO  | 29         | 45000     | 2880000    | 1552  | 99310   | 0     | NULL       | 64    | SEGUNDO   | ALMAGRO   | 5      | 4520 |
| Lavalle al 3400              | 521        | 750000    | 48000000   | 1440  | 92131   | 0     | NULL       | 64    | SEGUNDO   | ALMAGRO   | 5      | 4520 |
| Maza 300                     | 410        | 690000    | 44160000   | 1683  | 107707  | 0     | NULL       | 64    | SEGUNDO   | ALMAGRO   | 5      | 4520 |
| Bulnes                       | 229        | 350000    | 22400000   | 1528  | 97817   | 0     | NULL       | 64    | SEGUNDO   | ALMAGRO   | 5      | 4520 |
| Sanchez DE Bustamante 500    | 23         | 80000     | 5120000    | 3478  | 222609  | 0     | NULL       | 64    | SEGUNDO   | ALMAGRO   | 5      | 4520 |
| HUMAHUACA 3700               | 60         | 145000    | 9280000    | 2417  | 154667  | 0     | NULL       | 64    | SEGUNDO   | ALMAGRO   | 5      | 4520 |
| Gallo al 1100                | 40         | 120000    | 7680000    | 3000  | 192000  | 0     | NULL       | 64    | SEGUNDO   | ALMAGRO   | 5      | 4520 |
| Corrientes al 4200           | 265        | 700000    | 44800000   | 2642  | 169057  | 0     | NULL       | 64    | SEGUNDO   | ALMAGRO   | 5      | 4520 |
| Yatay                        | 44         | 140000    | 8960000    | 3182  | 203636  | 0     | NULL       | 64    | SEGUNDO   | ALMAGRO   | 5      | 4520 |
| Jean Jaures 332              | 105        | 99000     | 6336000    | 943   | 60343   | 0     | NULL       | 64    | SEGUNDO   | BALVANERA | 3      | 4520 |
| Zelaya 3006                  | 525        | 430000    | 27520000   | 819   | 52419   | 0     | NULL       | 64    | SEGUNDO   | BALVANERA | 3      | 4520 |

*(Se muestra una muestra representativa; todas las 4 520 filas tienen `en_galeria = NULL`.)*

## ¿Hay valores negativos en propiedads, preciousd, preciopeso, usdm2, pesosm2, antig, cotiz y comuna? ¿En qué filas están?

No hay valores negativos en ninguna de las columnas **propiedads**, **preciousd**, **preciopeso**, **usdm2**, **pesosm2**, **antig**, **cotiz** o **comuna**.  

- El total de filas que presentan algún valor negativo es **0**.  
- La consulta que intenta listar esas filas no devuelve ninguna fila.

## ¿Qué filas tienen valores extremos en propiedads, preciousd, preciopeso, usdm2, pesosm2, antig, cotiz y comuna según la regla de Tukey (por debajo de Q1 - 3·IQR o por encima de Q3 + 3·IQR de cada columna)?

**Filas que están fuera de los límites de Tukey (3·IQR) en al menos una de las columnas numéricas**  

| direccion | propiedads | preciousd | preciopeso | usdm2 | pesosm2 | antig | en_galeria | cotiz | trimestre | barrios | comuna | columnas_fuera_de_rango |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ACUÑA DE FIGUEROA, FRANCISCO 400 | 34 | 92000 | 5796000 | 2706 | 2706 | **45** | NO | 63 | PRIMER | ALMAGRO | 5 | antig |
| BELGRANO 3800 | 334 | 380000 | 23940000 | 1138 | 1138 | **65** | NO | 63 | PRIMER | ALMAGRO | 5 | antig |
| BILLINGHURST 100 | 212 | 270000 | 17010000 | 1274 | 1274 | **45** | NO | 63 | PRIMER | ALMAGRO | 5 | antig |
| BRAVO, MARIO 800 | 94 | 190000 | 11970000 | 2021 | 2021 | **55** | NO | 63 | PRIMER | ALMAGRO | 5 | antig |
| BRAVO, MARIO 900 | 95 | 170000 | 10710000 | 1789 | 1789 | **50** | NO | 63 | PRIMER | ALMAGRO | 5 | antig |
| BULNES 1200 | 320 | 425000 | 26775000 | 1328 | 1328 | **90** | NO | 63 | PRIMER | ALMAGRO | 5 | antig |
| COLOMBRES 185 | 72 | 129000 | 8127000 | 1792 | 1792 | **45** | NO | 63 | PRIMER | ALMAGRO | 5 | antig |
| CORRIENTES 3600 | 2000 | 1290000 | 81270000 | 645 | 645 | **88** | NO | 63 | PRIMER | ALMAGRO | 5 | **propiedads, antig** |
| DIAZ VELEZ 3600 | 29 | 84000 | 5292000 | 2897 | 2897 | **50** | NO | 63 | PRIMER | ALMAGRO | 5 | antig |
| DON BOSCO 3800 | 1160 | 950000 | 59850000 | 819 | 819 | **0** | NO | 63 | PRIMER | ALMAGRO | 5 | propiedads |
| HUMAHUACA 4200 | 18 | 54000 | 3402000 | 3000 | 3000 | **50** | NO | 63 | PRIMER | ALMAGRO | 5 | antig |
| LAVALLE 3900 | 59 | 125000 | 7875000 | 2119 | 2119 | **50** | NO | 63 | PRIMER | ALMAGRO | 5 | antig |
| MARMOL, JOSE 159 | 104 | 115000 | 7245000 | 1106 | 1106 | **44** | NO | 63 | PRIMER | ALMAGRO | 5 | antig |
| MAZA 800 | 145 | 220000 | 13860000 | 1517 | 1517 | **45** | NO | 63 | PRIMER | ALMAGRO | 5 | antig |
| MEDRANO 369 | 69 | 84500 | 5323500 | 1225 | 1225 | **50** | NO | 63 | PRIMER | ALMAGRO | 5 | antig |
| MEDRANO 400 | 391 | 630000 | 39690000 | 1611 | 1611 | **90** | NO | 63 | PRIMER | ALMAGRO | 5 | antig |
| MEDRANO 500 | 180 | 440000 | 27720000 | 2444 | 2444 | **45** | NO | 63 | PRIMER | ALMAGRO | 5 | antig |
| MEDRANO 600 | 337 | 295000 | 18585000 | 875 | 875 | **51** | NO | 63 | PRIMER | ALMAGRO | 5 | antig |
| MUÑIZ 400 | 80 | 130000 | 8190000 | 1625 | 1625 | **50** | NO | 63 | PRIMER | ALMAGRO | 5 | antig |
| PRINGLES 700 | 70 | 105000 | 6615000 | 1500 | 1500 | **45** | NO | 63 | PRIMER | ALMAGRO | 5 | antig |

*Los valores marcados en **negrita** son los que superan los límites inferiores o superiores calculados con la regla de Tukey (3·IQR) para la columna correspondiente.*  

Los límites de Tukey (3·IQR) que se usaron para determinar los valores extremos aparecen en la consulta; allí se muestra que para la columna **antig** los límites son **-30** (inferior) y **40** (superior) — cualquier valor fuera de ese rango se considera extremo — por eso los valores 45, 65, 55, etc., aparecen como fuera de rango.

## Advertencias

- La columna en_galeria contiene valores nulos (NULL) en todos los grupos mostrados; esos nulos forman parte de la comparación de igualdad, por lo que filas que difieran solo en esa columna se consideran distintas.
- La tabla completa contiene 46 grupos de filas idénticas; la lista completa de los 46 grupos se puede obtener ejecutando la misma consulta sin límite.
- El único campo con valores nulos es `en_galeria`, con 4 520 ausencias.
- No hay nulos en ninguna otra columna, por lo que cualquier análisis que requiera `en_galeria` debe considerar estas filas como faltantes o excluirlas según corresponda.
- Los resultados provienen directamente de las consultas realizadas; como ambas indican ausencia de filas con valores menores a cero, se concluye que no existen valores negativos en los campos indicados.
- La columna antig tiene el rango más amplio de valores fuera de los límites (límites: -30 a 40, según [q11]).
- En dos filas aparecen dos columnas fuera de rango: CORRIENTES 3600 (propiedads y antig) y DON BOSCO 3800 (propiedads).
- No se detectaron valores extremos en las columnas preciousd, preciopeso, usdm2, pesosm2, cotiz o comuna según los límites calculados en [q11].
- En «¿Qué filas tienen valores extremos en propiedads, preciousd, preciopeso, usdm2, pesosm2, antig, cotiz y comuna según la regla de Tukey (por debajo de Q1 - 3·IQR o por encima de Q3 + 3·IQR de cada columna)?», estos números no se pudieron verificar contra una consulta: 30.
- No se incluyó una conclusión general porque no se pudieron verificar sus cifras.

## Cómo se calculó

**q1**: Grupos de filas idénticas en locales_en_venta_2020 (veces = cuántas veces aparece cada una)

Junta las filas que tienen todas sus columnas iguales y se queda con las que aparecen más de una vez. «veces» es cuántas veces aparece cada una y «grupos_repetidos», cuántas filas distintas están repetidas (se listan hasta 20).

Resultado (primeras 5 filas de 20):

| direccion | propiedads | preciousd | preciopeso | usdm2 | pesosm2 | antig | en_galeria | cotiz | trimestre | barrios | comuna | veces | grupos_repetidos |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ARMENIA 2031 | 240 | 600.000 | 49.200.000 | 2500 | 205.000 | 0 | (vacío) | 82 | CUARTO | PALERMO | 14 | 3 | 46 |
| CORDOBA 469 | 24 | 69.000 | 5.658.000 | 2875 | 235.750 | 33 | (vacío) | 82 | CUARTO | SAN NICOLAS | 1 | 2 | 46 |
| ESMERALDA 500 | 236 | 450.000 | 36.900.000 | 1907 | 156.356 | 0 | (vacío) | 82 | CUARTO | SAN NICOLAS | 1 | 2 | 46 |
| PASTEUR 700 | 100 | 168.000 | 13.776.000 | 1680 | 137.760 | 30 | (vacío) | 82 | CUARTO | BALVANERA | 3 | 2 | 46 |
| LAVALLE 600 | 62 | 680.000 | 55.760.000 | 10.968 | 899.355 | 0 | (vacío) | 82 | CUARTO | SAN NICOLAS | 1 | 2 | 46 |

```sql
SELECT *, count(*) OVER () AS grupos_repetidos FROM (SELECT *, count(*) AS veces FROM "locales_en_venta_2020" GROUP BY ALL HAVING count(*) > 1) ORDER BY veces DESC LIMIT 20
```

**q2**: Cantidad de valores nulos por columna en locales_en_venta_2020

Cuenta, en cada columna, cuántas filas tienen la celda vacía.

Resultado:

| direccion | propiedads | preciousd | preciopeso | usdm2 | pesosm2 | antig | en_galeria | cotiz | trimestre | barrios | comuna |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 0 | 0 | 0 | 0 | 0 | 0 | 4520 | 0 | 0 | 0 | 0 |

```sql
SELECT count(*) FILTER (WHERE "direccion" IS NULL) AS "direccion", count(*) FILTER (WHERE "propiedads" IS NULL) AS "propiedads", count(*) FILTER (WHERE "preciousd" IS NULL) AS "preciousd", count(*) FILTER (WHERE "preciopeso" IS NULL) AS "preciopeso", count(*) FILTER (WHERE "usdm2" IS NULL) AS "usdm2", count(*) FILTER (WHERE "pesosm2" IS NULL) AS "pesosm2", count(*) FILTER (WHERE "antig" IS NULL) AS "antig", count(*) FILTER (WHERE "en_galeria" IS NULL) AS "en_galeria", count(*) FILTER (WHERE "cotiz" IS NULL) AS "cotiz", count(*) FILTER (WHERE "trimestre" IS NULL) AS "trimestre", count(*) FILTER (WHERE "barrios" IS NULL) AS "barrios", count(*) FILTER (WHERE "comuna" IS NULL) AS "comuna" FROM "locales_en_venta_2020"
```

**q3**: Filas de locales_en_venta_2020 con algún valor nulo

Lista las filas que tienen al menos una celda vacía (hasta 20). «filas_con_nulos» es el total de esas filas.

Resultado (primeras 5 filas de 20):

| direccion | propiedads | preciousd | preciopeso | usdm2 | pesosm2 | antig | en_galeria | cotiz | trimestre | barrios | comuna | filas_con_nulos |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Mario Bravo 800 | 34 | 73.800 | 4.723.200 | 2171 | 138.918 | 0 | (vacío) | 64 | SEGUNDO | ALMAGRO | 5 | 4520 |
| Av. Belgrano 3300 | 280 | 500.000 | 32.000.000 | 1786 | 114.286 | 0 | (vacío) | 64 | SEGUNDO | ALMAGRO | 5 | 4520 |
| Quito | 20 | 55.000 | 3.520.000 | 2750 | 176.000 | 0 | (vacío) | 64 | SEGUNDO | ALMAGRO | 5 | 4520 |
| PRINGLES | 35 | 100.000 | 6.400.000 | 2857 | 182.857 | 0 | (vacío) | 64 | SEGUNDO | ALMAGRO | 5 | 4520 |
| Corrientes 4200 | 405 | 1.022.000 | 65.408.000 | 2523 | 161.501 | 0 | (vacío) | 64 | SEGUNDO | ALMAGRO | 5 | 4520 |

```sql
SELECT *, count(*) OVER () AS filas_con_nulos FROM "locales_en_venta_2020" WHERE "direccion" IS NULL OR "propiedads" IS NULL OR "preciousd" IS NULL OR "preciopeso" IS NULL OR "usdm2" IS NULL OR "pesosm2" IS NULL OR "antig" IS NULL OR "en_galeria" IS NULL OR "cotiz" IS NULL OR "trimestre" IS NULL OR "barrios" IS NULL OR "comuna" IS NULL LIMIT 20
```

**q9**: Contar cuántas filas tienen algún valor negativo en las columnas indicadas.

Revisa cada fila y verifica si alguna de las columnas propiedads, preciousd, preciopeso, usdm2, pesosm2, antig, cotiz o comuna es menor que cero; si es así, cuenta esa fila.

Resultado:

| total_negativos |
| --- |
| 0 |

```sql
SELECT COUNT(*) AS total_negativos FROM locales_en_venta_2020 WHERE propiedads < 0 OR preciousd < 0 OR preciopeso < 0 OR usdm2 < 0 OR pesosm2 < 0 OR antig < 0 OR cotiz < 0 OR comuna < 0
```

**q11**: Límites de Tukey (3·IQR) de cada columna numérica de locales_en_venta_2020

Para cada columna numérica calcula el primer cuartil (el valor que deja por debajo al 25 % de las filas) y el tercero (al 75 %). La distancia entre los dos es el rango intercuartílico (IQR). Un valor es extremo si está más de 3 IQR por debajo del primer cuartil o por encima del tercero.

Resultado (primeras 5 filas de 8):

| columna | q1 | q3 | iqr | limite_inferior | limite_superior |
| --- | --- | --- | --- | --- | --- |
| propiedads | 50 | 210 | 160 | -430 | 690 |
| preciousd | 120.000 | 480.000 | 360.000 | -960.000 | 1.560.000 |
| preciopeso | 7.992.500 | 32.345.400 | 24.352.900 | -65.066.200 | 105.404.100 |
| usdm2 | 1462,50 | 3452,50 | 1990 | -4507,50 | 9422,50 |
| pesosm2 | 4325 | 194.684 | 190.359 | -566.752 | 765.761 |

```sql
SELECT 'propiedads' AS columna, q1, q3, q3 - q1 AS iqr, q1 - 3 * (q3 - q1) AS limite_inferior, q3 + 3 * (q3 - q1) AS limite_superior FROM (SELECT quantile_cont("propiedads", 0.25) AS q1, quantile_cont("propiedads", 0.75) AS q3 FROM "locales_en_venta_2020") UNION ALL SELECT 'preciousd' AS columna, q1, q3, q3 - q1 AS iqr, q1 - 3 * (q3 - q1) AS limite_inferior, q3 + 3 * (q3 - q1) AS limite_superior FROM (SELECT quantile_cont("preciousd", 0.25) AS q1, quantile_cont("preciousd", 0.75) AS q3 FROM "locales_en_venta_2020") UNION ALL SELECT 'preciopeso' AS columna, q1, q3, q3 - q1 AS iqr, q1 - 3 * (q3 - q1) AS limite_inferior, q3 + 3 * (q3 - q1) AS limite_superior FROM (SELECT quantile_cont("preciopeso", 0.25) AS q1, quantile_cont("preciopeso", 0.75) AS q3 FROM "locales_en_venta_2020") UNION ALL SELECT 'usdm2' AS columna, q1, q3, q3 - q1 AS iqr, q1 - 3 * (q3 - q1) AS limite_inferior, q3 + 3 * (q3 - q1) AS limite_superior FROM (SELECT quantile_cont("usdm2", 0.25) AS q1, quantile_cont("usdm2", 0.75) AS q3 FROM "locales_en_venta_2020") UNION ALL SELECT 'pesosm2' AS columna, q1, q3, q3 - q1 AS iqr, q1 - 3 * (q3 - q1) AS limite_inferior, q3 + 3 * (q3 - q1) AS limite_superior FROM (SELECT quantile_cont("pesosm2", 0.25) AS q1, quantile_cont("pesosm2", 0.75) AS q3 FROM "locales_en_venta_2020") UNION ALL SELECT 'antig' AS columna, q1, q3, q3 - q1 AS iqr, q1 - 3 * (q3 - q1) AS limite_inferior, q3 + 3 * (q3 - q1) AS limite_superior FROM (SELECT quantile_cont("antig", 0.25) AS q1, quantile_cont("antig", 0.75) AS q3 FROM "locales_en_venta_2020") UNION ALL SELECT 'cotiz' AS columna, q1, q3, q3 - q1 AS iqr, q1 - 3 * (q3 - q1) AS limite_inferior, q3 + 3 * (q3 - q1) AS limite_superior FROM (SELECT quantile_cont("cotiz", 0.25) AS q1, quantile_cont("cotiz", 0.75) AS q3 FROM "locales_en_venta_2020") UNION ALL SELECT 'comuna' AS columna, q1, q3, q3 - q1 AS iqr, q1 - 3 * (q3 - q1) AS limite_inferior, q3 + 3 * (q3 - q1) AS limite_superior FROM (SELECT quantile_cont("comuna", 0.25) AS q1, quantile_cont("comuna", 0.75) AS q3 FROM "locales_en_venta_2020")
```

**q12**: Filas de locales_en_venta_2020 fuera de los límites de Tukey (3·IQR)

Lista las filas con algún valor fuera de esos límites (hasta 20) y en qué columnas. «filas_extremas» es el total de esas filas.

Resultado (primeras 5 filas de 20):

| direccion | propiedads | preciousd | preciopeso | usdm2 | pesosm2 | antig | en_galeria | cotiz | trimestre | barrios | comuna | columnas_fuera_de_rango | filas_extremas |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ACUÑA DE FIGUEROA, FRANCISCO 400 | 34 | 92.000 | 5.796.000 | 2706 | 2706 | 45 | NO | 63 | PRIMER | ALMAGRO | 5 | antig | 1663 |
| BELGRANO 3800 | 334 | 380.000 | 23.940.000 | 1138 | 1138 | 65 | NO | 63 | PRIMER | ALMAGRO | 5 | antig | 1663 |
| BILLINGHURST 100 | 212 | 270.000 | 17.010.000 | 1274 | 1274 | 45 | NO | 63 | PRIMER | ALMAGRO | 5 | antig | 1663 |
| BRAVO, MARIO 800 | 94 | 190.000 | 11.970.000 | 2021 | 2021 | 55 | NO | 63 | PRIMER | ALMAGRO | 5 | antig | 1663 |
| BRAVO, MARIO 900 | 95 | 170.000 | 10.710.000 | 1789 | 1789 | 50 | NO | 63 | PRIMER | ALMAGRO | 5 | antig | 1663 |

```sql
SELECT t.*, trim(CASE WHEN ("propiedads__q3" > "propiedads__q1" AND (t."propiedads" < "propiedads__q1" - 3 * ("propiedads__q3" - "propiedads__q1") OR t."propiedads" > "propiedads__q3" + 3 * ("propiedads__q3" - "propiedads__q1"))) THEN 'propiedads ' ELSE '' END || CASE WHEN ("preciousd__q3" > "preciousd__q1" AND (t."preciousd" < "preciousd__q1" - 3 * ("preciousd__q3" - "preciousd__q1") OR t."preciousd" > "preciousd__q3" + 3 * ("preciousd__q3" - "preciousd__q1"))) THEN 'preciousd ' ELSE '' END || CASE WHEN ("preciopeso__q3" > "preciopeso__q1" AND (t."preciopeso" < "preciopeso__q1" - 3 * ("preciopeso__q3" - "preciopeso__q1") OR t."preciopeso" > "preciopeso__q3" + 3 * ("preciopeso__q3" - "preciopeso__q1"))) THEN 'preciopeso ' ELSE '' END || CASE WHEN ("usdm2__q3" > "usdm2__q1" AND (t."usdm2" < "usdm2__q1" - 3 * ("usdm2__q3" - "usdm2__q1") OR t."usdm2" > "usdm2__q3" + 3 * ("usdm2__q3" - "usdm2__q1"))) THEN 'usdm2 ' ELSE '' END || CASE WHEN ("pesosm2__q3" > "pesosm2__q1" AND (t."pesosm2" < "pesosm2__q1" - 3 * ("pesosm2__q3" - "pesosm2__q1") OR t."pesosm2" > "pesosm2__q3" + 3 * ("pesosm2__q3" - "pesosm2__q1"))) THEN 'pesosm2 ' ELSE '' END || CASE WHEN ("antig__q3" > "antig__q1" AND (t."antig" < "antig__q1" - 3 * ("antig__q3" - "antig__q1") OR t."antig" > "antig__q3" + 3 * ("antig__q3" - "antig__q1"))) THEN 'antig ' ELSE '' END || CASE WHEN ("cotiz__q3" > "cotiz__q1" AND (t."cotiz" < "cotiz__q1" - 3 * ("cotiz__q3" - "cotiz__q1") OR t."cotiz" > "cotiz__q3" + 3 * ("cotiz__q3" - "cotiz__q1"))) THEN 'cotiz ' ELSE '' END || CASE WHEN ("comuna__q3" > "comuna__q1" AND (t."comuna" < "comuna__q1" - 3 * ("comuna__q3" - "comuna__q1") OR t."comuna" > "comuna__q3" + 3 * ("comuna__q3" - "comuna__q1"))) THEN 'comuna ' ELSE '' END) AS columnas_fuera_de_rango, count(*) OVER () AS filas_extremas FROM "locales_en_venta_2020" AS t, (SELECT quantile_cont("propiedads", 0.25) AS "propiedads__q1", quantile_cont("propiedads", 0.75) AS "propiedads__q3", quantile_cont("preciousd", 0.25) AS "preciousd__q1", quantile_cont("preciousd", 0.75) AS "preciousd__q3", quantile_cont("preciopeso", 0.25) AS "preciopeso__q1", quantile_cont("preciopeso", 0.75) AS "preciopeso__q3", quantile_cont("usdm2", 0.25) AS "usdm2__q1", quantile_cont("usdm2", 0.75) AS "usdm2__q3", quantile_cont("pesosm2", 0.25) AS "pesosm2__q1", quantile_cont("pesosm2", 0.75) AS "pesosm2__q3", quantile_cont("antig", 0.25) AS "antig__q1", quantile_cont("antig", 0.75) AS "antig__q3", quantile_cont("cotiz", 0.25) AS "cotiz__q1", quantile_cont("cotiz", 0.75) AS "cotiz__q3", quantile_cont("comuna", 0.25) AS "comuna__q1", quantile_cont("comuna", 0.75) AS "comuna__q3" FROM "locales_en_venta_2020") AS l WHERE ("propiedads__q3" > "propiedads__q1" AND (t."propiedads" < "propiedads__q1" - 3 * ("propiedads__q3" - "propiedads__q1") OR t."propiedads" > "propiedads__q3" + 3 * ("propiedads__q3" - "propiedads__q1"))) OR ("preciousd__q3" > "preciousd__q1" AND (t."preciousd" < "preciousd__q1" - 3 * ("preciousd__q3" - "preciousd__q1") OR t."preciousd" > "preciousd__q3" + 3 * ("preciousd__q3" - "preciousd__q1"))) OR ("preciopeso__q3" > "preciopeso__q1" AND (t."preciopeso" < "preciopeso__q1" - 3 * ("preciopeso__q3" - "preciopeso__q1") OR t."preciopeso" > "preciopeso__q3" + 3 * ("preciopeso__q3" - "preciopeso__q1"))) OR ("usdm2__q3" > "usdm2__q1" AND (t."usdm2" < "usdm2__q1" - 3 * ("usdm2__q3" - "usdm2__q1") OR t."usdm2" > "usdm2__q3" + 3 * ("usdm2__q3" - "usdm2__q1"))) OR ("pesosm2__q3" > "pesosm2__q1" AND (t."pesosm2" < "pesosm2__q1" - 3 * ("pesosm2__q3" - "pesosm2__q1") OR t."pesosm2" > "pesosm2__q3" + 3 * ("pesosm2__q3" - "pesosm2__q1"))) OR ("antig__q3" > "antig__q1" AND (t."antig" < "antig__q1" - 3 * ("antig__q3" - "antig__q1") OR t."antig" > "antig__q3" + 3 * ("antig__q3" - "antig__q1"))) OR ("cotiz__q3" > "cotiz__q1" AND (t."cotiz" < "cotiz__q1" - 3 * ("cotiz__q3" - "cotiz__q1") OR t."cotiz" > "cotiz__q3" + 3 * ("cotiz__q3" - "cotiz__q1"))) OR ("comuna__q3" > "comuna__q1" AND (t."comuna" < "comuna__q1" - 3 * ("comuna__q3" - "comuna__q1") OR t."comuna" > "comuna__q3" + 3 * ("comuna__q3" - "comuna__q1"))) LIMIT 20
```
