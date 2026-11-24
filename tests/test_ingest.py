from datetime import datetime

import duckdb
import pandas as pd
import pytest

from analista.ingest import IngestError, column_name, ingest_file


def kinds(result, table=0):
    return {c.name: c.kind for c in result.tables[table].columns}


def test_csv_argentino_latin1_punto_y_coma_coma_decimal(write_csv, load):
    text = (
        "Fecha;Provincia;Monto ($);Cantidad\n"
        "05/01/2024;Córdoba;1.234,50;3\n"
        "17/02/2024;Neuquén;$ 980,00;1\n"
        "28/03/2024;Tucumán;12.000;2\n"
    )
    result, runner = load(write_csv(text, encoding="latin-1"))
    assert result.encoding == "cp1252"
    assert result.delimiter == ";"
    assert kinds(result) == {"fecha": "date", "provincia": "text", "monto": "float", "cantidad": "integer"}
    rows = runner.run("SELECT fecha, provincia, monto FROM datos ORDER BY fecha").rows
    assert rows[0] == ["2024-01-05", "Córdoba", 1234.5]
    assert rows[1][2] == 980.0
    assert rows[2][2] == 12000.0


def test_csv_formato_us_con_bom(write_csv, load):
    text = "﻿date,product,revenue\n2024-01-31,A,\"1,234.56\"\n2024-02-29,B,99.9\n"
    result, runner = load(write_csv(text))
    assert result.encoding == "utf-8-sig"
    assert kinds(result) == {"date": "date", "product": "text", "revenue": "float"}
    assert runner.run("SELECT sum(revenue) FROM datos").rows[0][0] == pytest.approx(1334.46)


def test_titulos_notas_al_pie_y_totales(write_csv, load):
    text = (
        "Cuadro 3. Ventas por región\n"
        "Fuente: elaboración propia\n"
        "\n"
        "Región;Ventas\n"
        "Norte;100\n"
        "Sur;200\n"
        "Total;300\n"
        "Nota: datos provisorios\n"
    )
    result, runner = load(write_csv(text))
    t = result.tables[0]
    assert [c.name for c in t.columns] == ["region", "ventas"]
    assert t.row_count == 2
    assert runner.run("SELECT sum(ventas) FROM datos").rows[0][0] == 300
    joined = " ".join(t.warnings)
    assert "antes del encabezado" in joined
    assert "notas al pie" in joined
    assert "Total" in joined


def test_fila_total_con_coma_decimal_y_celdas_vacias(write_csv, load):
    # Caso real: el total con formato argentino hacía que la fila no se detectara,
    # duplicaba las sumas y además impedía leer la columna de fechas.
    text = (
        "Fecha;Rubro;Importe\n"
        "05/01/2024;Luz;45.230,10\n"
        "03/03/2024;Luz;51.002,75\n"
        "TOTAL GENERAL;;96.232,85\n"
    )
    result, runner = load(write_csv(text))
    assert kinds(result)["fecha"] == "date"
    assert runner.run("SELECT sum(importe) FROM datos").rows[0][0] == pytest.approx(96232.85)


def test_codigos_con_ceros_a_la_izquierda_quedan_como_texto(write_csv, load):
    result, runner = load(write_csv("codigo,valor\n00123,1\n04500,2\n"))
    assert kinds(result)["codigo"] == "text"
    assert runner.run("SELECT codigo FROM datos ORDER BY 1").rows == [["00123"], ["04500"]]


def test_fechas_ambiguas_asumen_dd_mm_y_avisan(write_csv, load):
    result, runner = load(write_csv("fecha,x\n01/02/2024,1\n03/04/2024,2\n"))
    assert runner.run("SELECT min(fecha) FROM datos").rows[0][0] == "2024-02-01"
    assert any("ambiguas" in w for w in result.tables[0].warnings)


def test_fechas_mm_dd_inequivocas(write_csv, load):
    result, runner = load(write_csv("fecha,x\n12/31/2024,1\n01/15/2024,2\n"))
    assert kinds(result)["fecha"] == "date"
    assert runner.run("SELECT max(fecha) FROM datos").rows[0][0] == "2024-12-31"
    assert not any("ambiguas" in w for w in result.tables[0].warnings)


def test_nulos_y_valores_rotos_parciales(write_csv, load):
    rows = [f"{i},{i * 10}" for i in range(1, 40)] + ["40,s/d", "41,N/A", "42,error"]
    result, runner = load(write_csv("id,monto\n" + "\n".join(rows) + "\n"))
    assert kinds(result)["monto"] == "integer"
    assert runner.run("SELECT count(*) - count(monto) FROM datos").rows[0][0] == 3
    assert any("'error'" in w for w in result.tables[0].warnings)


def test_columna_con_mucho_texto_no_se_fuerza_a_numero(write_csv, load):
    result, _ = load(write_csv("x\n1\n2\nhola\n"))
    assert kinds(result)["x"] == "text"


def test_porcentajes_y_negativos_contables(write_csv, load):
    result, runner = load(write_csv('tasa;saldo\n12,5%;(1.000,00)\n3%;-50\n'))
    assert runner.run("SELECT tasa, saldo FROM datos ORDER BY saldo").rows == [[12.5, -1000.0], [3.0, -50.0]]


def test_encabezados_raros_y_duplicados(write_csv, load):
    result, _ = load(write_csv("Año,Año,,Ventas (US$)\n2024,2023,x,1\n"))
    cols = result.tables[0].columns
    assert [c.name for c in cols] == ["ano", "ano_2", "col_3", "ventas_us"]
    assert cols[0].original == "Año"


def test_tabla_ancha_con_anios_como_encabezado(write_csv, load):
    text = "Exportaciones por provincia\nProvincia;2022;2023\nSalta;10;12\nJujuy;5;6\n"
    result, _ = load(write_csv(text))
    assert [c.name for c in result.tables[0].columns] == ["provincia", "c_2022", "c_2023"]


def test_excel_varias_hojas_con_titulo(tmp_path, load):
    path = tmp_path / "libro.xlsx"
    with pd.ExcelWriter(path) as xw:
        pd.DataFrame([["Informe mensual", None], ["Mes", "Importe"],
                      [datetime(2024, 1, 1), 10.0], [datetime(2024, 2, 1), 20.5]]).to_excel(
            xw, sheet_name="Ventas 2024", header=False, index=False)
        pd.DataFrame({"Gasto": ["Luz", "Gas"], "Monto": [100, 200]}).to_excel(xw, sheet_name="Gastos", index=False)
        pd.DataFrame().to_excel(xw, sheet_name="Vacía", index=False)
    result, runner = load(path)
    assert [t.name for t in result.tables] == ["ventas_2024", "gastos"]
    assert kinds(result, 0) == {"mes": "date", "importe": "float"}
    assert kinds(result, 1) == {"gasto": "text", "monto": "integer"}
    assert runner.run("SELECT sum(importe) FROM ventas_2024").rows[0][0] == 30.5


def test_parquet(tmp_path, load):
    path = tmp_path / "viajes.parquet"
    duckdb.sql(f"COPY (SELECT DATE '2024-01-01' AS d, 3.5::DOUBLE AS km) TO '{path.as_posix()}' (FORMAT parquet)")
    result, runner = load(path)
    assert kinds(result) == {"d": "date", "km": "float"}
    assert runner.run("SELECT km FROM viajes").rows == [[3.5]]


@pytest.mark.parametrize("name,content,msg", [
    ("vacio.csv", b"", "vacío"),
    ("viejo.xls", b"x", ".xls"),
    ("foto.png", b"x", "no soportado"),
])
def test_errores_claros(tmp_path, name, content, msg):
    p = tmp_path / name
    p.write_bytes(content)
    with pytest.raises(IngestError, match=msg):
        ingest_file(p, tmp_path / "db.duckdb")


def test_column_name():
    assert column_name("  Importe Neto (ARS) ", 1) == "importe_neto_ars"
    assert column_name("%", 4) == "col_4"
