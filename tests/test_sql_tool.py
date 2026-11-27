"""La tool de SQL es la superficie de ataque de la demo pública: estos tests importan."""

import pytest


@pytest.fixture
def runner(write_csv, load, tmp_path):
    csv = write_csv("producto,ventas\nA,10\nB,20\nC,30\n")
    _, r = load(csv, max_rows=2, timeout_s=1.0)
    return r


def test_select_ok(runner):
    res = runner.run("SELECT producto, ventas FROM datos WHERE ventas > 15 ORDER BY ventas;")
    assert res.ok, res.error
    assert res.columns == ["producto", "ventas"]
    assert res.rows == [["B", 20], ["C", 30]]
    assert not res.truncated


def test_ids_de_consulta_correlativos(runner):
    assert runner.run("SELECT 1").query_id == "q1"
    assert runner.run("SELECT 2").query_id == "q2"


def test_limite_de_filas(runner):
    res = runner.run("SELECT * FROM datos ORDER BY ventas")
    assert res.ok and len(res.rows) == 2 and res.truncated
    assert "truncado" in res.to_prompt()


def test_error_util_para_autocorreccion(runner):
    res = runner.run("SELECT venta FROM datos")
    assert not res.ok
    assert "venta" in res.error and "ventas" in res.error  # DuckDB sugiere la columna correcta
    assert res.to_prompt().startswith("[q1] ERROR:")


@pytest.mark.parametrize("sql", [
    "DROP TABLE datos",
    "DELETE FROM datos",
    "UPDATE datos SET ventas = 0",
    "INSERT INTO datos VALUES ('Z', 1)",
    "CREATE TABLE x AS SELECT 1",
    "ATTACH 'otra.duckdb'",
    "INSTALL httpfs",
    "LOAD httpfs",
    "SET enable_external_access = true",
    "PRAGMA database_list",
    "COPY datos TO 'fuga.csv'",
    "EXPORT DATABASE 'fuga'",
    "CALL pragma_version()",
    "SELECT 1; DROP TABLE datos",
])
def test_sentencias_no_select_rechazadas(runner, sql):
    res = runner.run(sql)
    assert not res.ok
    assert runner.run("SELECT count(*) FROM datos").rows == [[3]]  # los datos siguen intactos


@pytest.mark.parametrize("sql", [
    "SELECT * FROM read_csv('{secreto}')",
    "SELECT * FROM read_text('{secreto}')",
    "SELECT * FROM '{secreto}'",
    "SELECT * FROM glob('*')",
    "SELECT * FROM read_csv('https://example.com/x.csv')",
])
def test_select_no_puede_leer_archivos_ni_red(runner, tmp_path, sql):
    secreto = tmp_path / "secreto.csv"
    secreto.write_text("clave\nhunter2\n")
    res = runner.run(sql.format(secreto=secreto.as_posix()))
    assert not res.ok
    assert "hunter2" not in res.to_prompt()


def test_configuracion_bloqueada(runner):
    # Aunque llegara a ejecutarse un SET, la configuración está bloqueada.
    with pytest.raises(Exception):
        runner.con.execute("SET enable_external_access = true")


def test_escritura_bloqueada_por_el_motor(runner):
    # Segunda capa: aunque la validación fallara, la base está abierta en solo lectura.
    with pytest.raises(Exception):
        runner.con.execute("CREATE TABLE x AS SELECT 1")


def test_timeout(runner):
    res = runner.run("SELECT count(*) FROM range(100000) a, range(100000) b WHERE a.range * b.range % 7 = 3")
    assert not res.ok
    assert "tiempo máximo" in res.error
    assert res.elapsed_s < 5
    assert runner.run("SELECT 1").ok  # la conexión sigue usable


def test_valores_serializables(runner):
    res = runner.run("SELECT DATE '2024-01-05' AS d, 1.5::DECIMAL(10,2) AS m, NULL AS n, 'x' AS t")
    assert res.rows == [["2024-01-05", 1.5, None, "x"]]
    assert "NULL" in res.to_prompt()


def test_resultados_deterministas(write_csv, load):
    # Caso real: con 2 hilos la misma consulta devolvía a veces otro orden u otros decimales,
    # y la evaluación no se podía reproducir desde la caché.
    rows = "\n".join(f"{p};{i * 1.1}" for i in range(2000) for p in ("A", "B", "C", "D", "E"))
    _, runner = load(write_csv(f"producto;importe\n{rows}\n"))
    sql = "SELECT producto, sum(importe * 0.97) AS neto FROM datos GROUP BY producto"
    assert len({runner.run(sql).to_prompt().split("\n", 1)[1] for _ in range(20)}) == 1
