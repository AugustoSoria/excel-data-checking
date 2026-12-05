"""API de la demo (FastAPI) y eventos por agente, con LLMs simulados."""

from __future__ import annotations

import json

import pytest

from analista.demo import service
from analista.demo.events import AgentEvents
from fakes import ScriptedLLM, as_json, chat_model, cifra, extraction, final, sql

APROBADO = as_json({"aprobado": True, "problemas": [], "instrucciones": ""})
RECHAZADO = as_json({"aprobado": False, "problemas": ["no filtra el período"], "instrucciones": "filtrá"})


# ---------------------------------------------------------------------------
# Eventos
# ---------------------------------------------------------------------------

def test_eventos_por_agente_con_el_rechazo_del_critic(tmp_path):
    ws = service.Workspace.create(tmp_path)
    ws.load("ventas.csv", "Producto;Ventas\nA;10\nB;20\n".encode())
    big = chat_model([sql("SELECT sum(ventas) FROM ventas"), final("Total 30 [q1]."), RECHAZADO,
                      sql("SELECT sum(ventas) AS t FROM ventas"), final("Total 30 [q2]."), APROBADO], "grande")
    small = chat_model([as_json({"subpreguntas": ["¿Total?"]}), extraction([cifra(30, "q1")]),
                        extraction([cifra(30, "q2")])], "chico")
    rec = AgentEvents()
    service.ask(ws, "¿Total?", big, small, approve_plan=False, config={"callbacks": [rec]})

    turns = [(e["agent"], e["type"]) for e in rec.events if e["type"] in ("agent_start", "agent_end")]
    agents = [a for a, kind in turns if kind == "agent_start"]
    assert agents == ["planner", "analyst", "critic", "analyst", "critic", "visualizer", "reporter"]
    critics = [e for e in rec.events if e["type"] == "agent_end" and e["agent"] == "critic"]
    assert critics[0]["approved"] is False and critics[0]["retry"] and "período" in critics[0]["problems"][0]
    assert critics[1]["approved"] is True
    sqls = [e for e in rec.events if e["type"] == "sql"]
    assert [q["query_id"] for q in sqls] == ["q1", "q2"] and all(q["ok"] and q["rows"] == 1 for q in sqls)
    llm = [e for e in rec.events if e["type"] == "llm"]
    assert {(e["agent"], e["model"]) for e in llm} >= {("planner", "chico"), ("analyst", "grande"), ("critic", "grande")}
    assert all(b["t"] >= a["t"] for a, b in zip(rec.events, rec.events[1:]))
    json.dumps(rec.events)  # se guarda como JSON en los ejemplos precalculados


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

@pytest.fixture
def api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import analista.llm
    from analista.api import server

    monkeypatch.setattr(server, "WORK_ROOT", tmp_path / "demo")
    monkeypatch.setenv("DEMO_PREGUNTAS_POR_IP", "1")
    scripts: dict[str, ScriptedLLM] = {}
    monkeypatch.setattr(analista.llm, "make_llm", lambda *a, **k: scripts["grande"])
    monkeypatch.setattr(analista.llm, "make_small_llm", lambda *a, **k: scripts["chico"])
    server.reset_shared()
    with TestClient(server.app) as client:
        yield client, scripts
    server.reset_shared()


def _events(client, rid: str, desde: int = 0) -> list[dict]:
    out = []
    with client.stream("GET", f"/api/corridas/{rid}/eventos", params={"desde": desde}) as r:
        for line in r.iter_lines():
            if line.startswith("data: ") and line != "data: {}":
                out.append(json.loads(line[6:]))
            if line.startswith("event: fin"):
                break
    return out


def test_api_de_punta_a_punta(api):
    client, scripts = api
    scripts["grande"] = ScriptedLLM([sql("SELECT sum(importe) AS total FROM gastos"),
                                     final("El total fue 127466.35 [q1]."), APROBADO])
    scripts["chico"] = ScriptedLLM([as_json({"subpreguntas": ["¿Cuál fue el total de gastos?"]}),
                                    extraction([cifra(127466.35, "q1")])])
    info = client.get("/api/info").json()
    assert info["preguntas_restantes"] == 1 and info["datasets"][0]["slug"] == "gastos"

    sid = client.post("/api/sesiones").json()["id"]
    data = client.post(f"/api/sesiones/{sid}/datos", data={"ejemplo": "gastos"}).json()
    assert data["tablas"][0]["nombre"] == "gastos" and data["sugerencias"]
    assert any(c["nombre"] == "importe" for c in data["tablas"][0]["columnas"])

    rid = client.post(f"/api/sesiones/{sid}/preguntas", json={"pregunta": "¿Cuánto se gastó?"}).json()["id"]
    first = _events(client, rid)
    assert first[0] == {**first[0], "type": "agent_start", "agent": "planner"}
    assert first[-1]["type"] == "plan" and first[-1]["plan"] == ["¿Cuál fue el total de gastos?"]

    assert client.post(f"/api/corridas/{rid}/plan", json={"plan": None}).json() == {"ok": True}
    rest = _events(client, rid, desde=len(first))
    kinds = [e["type"] for e in rest]
    assert "sql" in kinds and kinds[-1] == "report"
    report = rest[-1]
    assert "El total fue 127466.35." in report["markdown"] and report["pdf"]
    assert client.get(f"{report['archivos']}/informe.md").status_code == 200
    assert client.get(f"{report['archivos']}/..%2Fsecreto.md").status_code == 404

    # Límite de 1 pregunta por día.
    r = client.post(f"/api/sesiones/{sid}/preguntas", json={"pregunta": "¿Otra?"})
    assert r.status_code == 429 and "máximo de 1" in r.json()["detail"]


def test_archivo_invalido_y_sesion_inexistente(api):
    client, _ = api
    sid = client.post("/api/sesiones").json()["id"]
    r = client.post(f"/api/sesiones/{sid}/datos", files={"archivo": ("viejo.xls", b"x")})
    assert r.status_code == 400 and ".xls" in r.json()["detail"]
    big = b"A;B\n" + b"1;2\n" * (service.MAX_UPLOAD_MB * 1024 * 1024 // 4)
    r = client.post(f"/api/sesiones/{sid}/datos", files={"archivo": ("grande.csv", big)})
    assert r.status_code == 400 and f"{service.MAX_UPLOAD_MB} MB" in r.json()["detail"]
    # Mucho más grande: se corta por el Content-Length, antes de leer el cuerpo.
    r = client.post(f"/api/sesiones/{sid}/datos", files={"archivo": ("enorme.csv", big * 2)})
    assert r.status_code == 413 and f"{service.MAX_UPLOAD_MB} MB" in r.json()["detail"]
    assert client.post("/api/sesiones/nada/datos", data={"ejemplo": "gastos"}).status_code == 404


def test_ejemplos_precalculados(api):
    client, _ = api
    examples = client.get("/api/ejemplos").json()
    assert examples and {"id", "pregunta", "tokens", "eventos"} <= set(examples[0])
    detail = client.get(f"/api/ejemplos/{examples[0]['id']}").json()
    assert detail["markdown"].startswith("# ")
    assert client.get(f"/api/ejemplos/{examples[0]['id']}/archivos/informe.md").status_code == 200


def test_visor_de_datos_y_descarga_del_original(api):
    client, _ = api
    sid = client.post("/api/sesiones").json()["id"]
    assert client.get(f"/api/sesiones/{sid}/tablas/ventas").status_code == 404  # sin datos
    csv = "Ventas 2025;;\nProducto;Sucursal;Importe\nA;Norte;1.500,50\nB;Sur;20\nC;Norte;11.241.221,22\nTotal;;11.243.241,72\n"
    tabla = client.post(f"/api/sesiones/{sid}/datos",
                        files={"archivo": ("Mis ventas.csv", csv.encode("cp1252"))}).json()["tablas"][0]["nombre"]

    page = client.get(f"/api/sesiones/{sid}/tablas/{tabla}").json()
    assert page["total"] == 3 and [c["nombre"] for c in page["columnas"]] == ["producto", "sucursal", "importe"]
    assert page["filas"][0] == [1, "A", "Norte", 1500.5]  # limpia: sin título ni fila de Total
    # Orden por columna, búsqueda de texto y de una cifra escrita como en el informe.
    ordered = client.get(f"/api/sesiones/{sid}/tablas/{tabla}", params={"orden": "importe", "desc": True}).json()
    assert [f[1] for f in ordered["filas"]] == ["C", "A", "B"]
    assert client.get(f"/api/sesiones/{sid}/tablas/{tabla}", params={"buscar": "norte"}).json()["total"] == 2
    found = client.get(f"/api/sesiones/{sid}/tablas/{tabla}", params={"buscar": "11.241.221,22"}).json()
    assert found["total"] == 1 and found["filas"][0][1] == "C"
    assert client.get(f"/api/sesiones/{sid}/tablas/{tabla}", params={"buscar": "50%_"}).json()["total"] == 0
    # Nada que no sea una tabla o columna de la ingesta llega al SQL.
    assert client.get(f"/api/sesiones/{sid}/tablas/{tabla}", params={"orden": "importe; DROP"}).status_code == 404
    assert client.get(f"/api/sesiones/{sid}/tablas/otra").status_code == 404

    original = client.get(f"/api/sesiones/{sid}/original")
    assert original.status_code == 200 and original.content == csv.encode("cp1252")
    assert "Mis%20ventas.csv" in original.headers["content-disposition"] or \
        "Mis ventas.csv" in original.headers["content-disposition"]


def test_visor_mientras_corre_una_pregunta(tmp_path):
    """El visor abre otra conexión a la base mientras la pregunta tiene la suya."""
    ws = service.Workspace.create(tmp_path)
    ws.load("ventas.csv", "Producto;Ventas\nA;10\nB;20\n".encode())
    with ws.runner() as busy:
        assert busy.run("SELECT 1").ok
        assert service.table_page(ws, "ventas")["total"] == 2
