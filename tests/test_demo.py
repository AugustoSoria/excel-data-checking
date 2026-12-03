"""Demo pública: límites de uso, sesiones y ejemplos (con LLMs simulados). La API está en test_api.py."""

from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
import time

import pytest

from analista.agents.pipeline import PipelineResult, PlanApproval
from analista.demo import service
from analista.demo.examples import DATASETS, load_precomputed
from analista.demo.limits import UsageLimits, client_ip
from fakes import ScriptedLLM, as_json, cifra, extraction, final, sql

APROBADO = as_json({"aprobado": True, "problemas": [], "instrucciones": ""})


# ---------------------------------------------------------------------------
# Límites
# ---------------------------------------------------------------------------

def limits(tmp_path, today=dt.date(2026, 12, 1), **kw):
    defaults = dict(questions_per_ip=2, tokens_per_day=100_000, min_tokens_to_start=30_000)
    return UsageLimits(tmp_path / "l.sqlite", today=lambda: today, **{**defaults, **kw})


def test_limite_por_visitante(tmp_path):
    lim = limits(tmp_path)
    assert lim.reserve("1.1.1.1").allowed and lim.reserve("1.1.1.1").allowed
    third = lim.reserve("1.1.1.1")
    assert not third.allowed and "máximo de 2" in third.reason
    assert lim.reserve("2.2.2.2").allowed  # otro visitante no se ve afectado
    assert lim.questions_left("1.1.1.1") == 0
    # Al día siguiente se renueva.
    assert limits(tmp_path, today=dt.date(2026, 12, 2)).reserve("1.1.1.1").allowed


def test_presupuesto_global_de_tokens(tmp_path):
    lim = limits(tmp_path)
    lim.record_tokens(60_000)
    assert lim.tokens_left() == 40_000 and lim.check("1.1.1.1").allowed
    lim.record_tokens(15_000)  # quedan 25.000: menos que lo que puede gastar una pregunta
    decision = lim.reserve("1.1.1.1")
    assert not decision.allowed and "límite de uso de hoy" in decision.reason
    assert lim.questions_left("1.1.1.1") == 2  # una pregunta rechazada no se descuenta


def test_no_se_guardan_las_ip(tmp_path):
    lim = limits(tmp_path)
    lim.reserve("203.0.113.7")
    conn = sqlite3.connect(tmp_path / "l.sqlite")
    stored = conn.execute("SELECT visitante FROM preguntas").fetchall()
    conn.close()
    assert stored and "203.0.113.7" not in str(stored)


def test_ip_del_visitante():
    assert client_ip({"X-Forwarded-For": "203.0.113.7, 10.0.0.1"}, "10.0.0.1") == "203.0.113.7"
    assert client_ip({}, "198.51.100.2") == "198.51.100.2"
    assert client_ip(None, None) == "local"
    assert client_ip({}, object()) == "local"  # no es un texto


# ---------------------------------------------------------------------------
# Sesiones
# ---------------------------------------------------------------------------

def test_validacion_de_archivos():
    assert service.validate_upload("datos.csv", 1000) is None
    assert service.validate_upload("datos.XLSX", 1000) is None
    assert "xls" in service.validate_upload("viejo.xls", 1000)
    assert service.validate_upload("script.py", 1000) is not None
    assert "2 MB" in service.validate_upload("grande.csv", 2 * 1024 * 1024 + 1)
    assert service.validate_upload("vacio.csv", 0) is not None


def test_excel_que_descomprime_demasiado():
    """Un .xlsx es un zip: uno muy repetitivo entra en el límite de MB pero ocupa mucho al abrirlo."""
    import io
    import zipfile

    def xlsx(sheet_mb: int) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("xl/worksheets/sheet1.xml", b"<c><v>1</v></c>" * (sheet_mb * 1024 * 1024 // 15))
        return buf.getvalue()

    chico = xlsx(1)
    assert service.validate_upload("datos.xlsx", len(chico), chico) is None
    grande = xlsx(service.MAX_EXCEL_UNPACKED_MB + 10)
    assert len(grande) < service.MAX_UPLOAD_MB * 1024 * 1024
    assert "descomprimirlo" in service.validate_upload("datos.xlsx", len(grande), grande)
    assert "válido" in service.validate_upload("datos.xlsx", 3, b"abc")


def test_cada_sesion_tiene_su_carpeta_y_se_borran_las_viejas(tmp_path):
    a, b = service.Workspace.create(tmp_path), service.Workspace.create(tmp_path)
    assert a.folder != b.folder and a.folder.parent == b.folder.parent == tmp_path
    old = time.time() - 3 * 3600
    os.utime(a.folder, (old, old))
    assert service.cleanup_old(tmp_path, ttl_s=2 * 3600) == 1
    assert not a.folder.exists() and b.folder.exists()


def test_el_nombre_del_archivo_no_sale_de_la_carpeta(tmp_path):
    ws = service.Workspace.create(tmp_path)
    ing = ws.load("../../../otro lugar.csv", "A;B\n1;2\n".encode())
    assert ing.tables[0].row_count == 1
    assert all(ws.folder in p.parents for p in ws.folder.rglob("*"))
    assert not (tmp_path.parent / "otro lugar.csv").exists()


def test_pregunta_con_aprobacion_del_plan(tmp_path):
    ws = service.Workspace.create(tmp_path)
    ws.load("ventas.csv", "Producto;Ventas\nA;10\nB;20\n".encode())
    small = ScriptedLLM([as_json({"subpreguntas": ["¿Total?"]})])
    steps: list[str] = []
    out = service.ask(ws, "¿Total?", ScriptedLLM([]), small, approve_plan=True, progress=steps.append,
                      thread_id="t1")
    assert isinstance(out.result, PlanApproval) and out.result.thread_id == "t1"
    big = ScriptedLLM([sql("SELECT sum(ventas) FROM ventas"), final("Total 30 [q1]."), APROBADO])
    out = service.resume(ws, "t1", big, ScriptedLLM([extraction([cifra(30, "q1")])]), plan=True,
                         progress=steps.append)
    assert isinstance(out.result, PipelineResult) and "Total 30." in out.result.report_markdown
    assert steps[0] == service.STEP_LABELS["planificar"] and service.STEP_LABELS["reportar"] in steps


# ---------------------------------------------------------------------------
# Ejemplos
# ---------------------------------------------------------------------------

def test_los_datasets_de_ejemplo_se_pueden_leer(tmp_path):
    for ds in DATASETS:
        assert ds.path.exists(), ds.path
        ws = service.Workspace.create(tmp_path)
        assert ws.load(ds.path.name, ds.path.read_bytes()).tables[0].row_count >= 9


def test_precalculados(tmp_path):
    good = tmp_path / "gastos-1"
    good.mkdir()
    (good / "informe.md").write_text("# ¿Hay algo raro?", encoding="utf-8")
    (good / "meta.json").write_text(json.dumps({
        "dataset": "gastos", "pregunta": DATASETS[0].preguntas[0], "fecha": "2026-12-01",
        "modelo": "m", "tokens": 100, "segundos": 1.5, "traza": None}), encoding="utf-8")
    broken = tmp_path / "roto"
    broken.mkdir()
    (broken / "meta.json").write_text("{", encoding="utf-8")
    found = load_precomputed(tmp_path)
    assert [e.folder for e in found] == [good] and found[0].markdown.startswith("# ¿Hay")
