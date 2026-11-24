from pathlib import Path

import pytest

from analista.ingest import ingest_file
from analista.sql_tool import SQLRunner


@pytest.fixture
def load(tmp_path: Path):
    """Ingiere un archivo y devuelve (resultado, runner). Cierra el runner al final."""
    runners: list[SQLRunner] = []

    def _load(path: Path, **runner_kwargs):
        result = ingest_file(path, tmp_path / f"db_{len(runners)}.duckdb")
        runner = SQLRunner(result.db_path, **runner_kwargs)
        runners.append(runner)
        return result, runner

    yield _load
    for r in runners:
        r.close()


@pytest.fixture
def write_csv(tmp_path: Path):
    def _write(text: str, name: str = "datos.csv", encoding: str = "utf-8") -> Path:
        p = tmp_path / name
        p.write_bytes(text.encode(encoding))
        return p

    return _write
