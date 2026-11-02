"""Pruebas sin inferencias externas ni datos laborales precargados."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import uuid

import pytest
from fastapi.testclient import TestClient

from go_ute import db, flexible, router
from go_ute.app import app
from go_ute.auth import require_operator, verify_origin

SCHEMA = {"metros_traza": {"tipo": "numero", "unidad": "m", "obligatorio": True},
          "estado": {"tipo": "texto", "obligatorio": True}}


def test_schema_is_generic_and_rejects_unsafe_values():
    assert flexible._schema(SCHEMA) == SCHEMA
    with pytest.raises(flexible.InvalidProposal):
        flexible._schema({"x;DROP TABLE obras": {"tipo": "texto"}})
    with pytest.raises(flexible.InvalidProposal):
        flexible._values({"metros_traza": True, "estado": "previsto"}, SCHEMA)
    with pytest.raises(flexible.InvalidProposal):
        flexible._values({"metros_traza": 7}, SCHEMA)
    assert flexible._values({"metros_traza": 7, "estado": "realizado"}, SCHEMA)["metros_traza"] == 7


def test_confirmation_is_explicit_uuid_not_implicit_agreement():
    ref = str(uuid.uuid4())
    assert flexible.decision_from_message("Confirmo propuesta " + ref) == (ref, True)
    assert flexible.decision_from_message("Descarto propuesta " + ref) == (ref, False)
    assert flexible.decision_from_message("dale") is None
    assert flexible.decision_from_message("confirmo todo") is None


def test_router_is_not_called_or_db_read_when_gate_disabled(monkeypatch):
    monkeypatch.setenv("GO_ROUTER_ENABLED", "0")
    monkeypatch.setattr(flexible, "context", lambda message: (_ for _ in ()).throw(AssertionError("No DB")))
    monkeypatch.setattr(router, "answer", lambda *a: (_ for _ in ()).throw(AssertionError("No inference")))
    with pytest.raises(router.RouterUnavailable):
        flexible.interpret("Hola", [])


def test_model_proposes_new_category_but_never_commits_it(monkeypatch):
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setattr(flexible, "context", lambda message: '{"obras":[],"categorias":[]}')
    payload = {"go_intent": "v1", "intent": "define_type", "record_type": "medicion",
               "schema": SCHEMA}
    monkeypatch.setattr(router, "answer", lambda messages: json.dumps(payload))
    seen = []
    monkeypatch.setattr(flexible, "stage", lambda data, text: (
        seen.append((data, text)) or {"phase": "flexible_pending", "reply": "Confirmar"}
    ))
    result = flexible.interpret("Quiero registrar mediciones", [])
    assert result["phase"] == "flexible_pending"
    assert seen[0][0] == payload


def test_stage_only_inserts_proposal_not_official_record(monkeypatch):
    statements = []
    class Result:
        def fetchone(self): return (1, SCHEMA)
    class Conn:
        def execute(self, sql, params):
            statements.append((sql, params))
            return Result()
    @contextmanager
    def fake_connection():
        yield Conn()
    monkeypatch.setattr(db, "connection", fake_connection)
    result = flexible.stage(
        {"intent": "record", "record_type": "medicion", "budget": "1093",
         "values": {"metros_traza": 7, "estado": "realizado"}},
        "Se midieron 7 metros de traza en obra 1093",
    )
    assert result["phase"] == "flexible_pending"
    assert uuid.UUID(result["proposal_id"])
    assert len([sql for sql, _ in statements if "INSERT INTO go_record_proposals" in sql]) == 1
    assert not any("INSERT INTO go_record_events" in sql for sql, _ in statements)


def test_confirmation_creates_versioned_event_and_audit_atomically(monkeypatch):
    statements = []
    proposal = ("record", "medicion", 1, "1093",
                {"metros_traza": 7, "estado": "realizado"}, None, "pendiente",
                None, None)
    class Result:
        def __init__(self, row=None): self.row = row
        def fetchone(self): return self.row
    class Conn:
        def execute(self, sql, params):
            statements.append((sql, params))
            if "FROM go_record_proposals WHERE" in sql: return Result(proposal)
            if "FROM go_record_types WHERE" in sql: return Result((1, SCHEMA))
            if "SELECT id FROM obras" in sql: return Result((uuid.uuid4(),))
            return Result()
    @contextmanager
    def fake_connection():
        yield Conn()
    monkeypatch.setattr(db, "connection", fake_connection)
    result = flexible.decide(str(uuid.uuid4()), True)
    assert result["phase"] == "decision_confirmed"
    assert len([sql for sql, _ in statements if "INSERT INTO go_record_events" in sql]) == 1
    assert len([sql for sql, _ in statements if "INSERT INTO go_chat_turns" in sql]) == 1
    audit = [(sql, params) for sql, params in statements if "INSERT INTO go_chat_turns" in sql][0]
    assert "flexible_proposal_id" in audit[0]
    assert isinstance(audit[1][-1], uuid.UUID)


def test_query_uses_official_events_not_chat_history(monkeypatch):
    ref = uuid.uuid4()
    class Result:
        def fetchall(self):
            return [(ref, "medicion", 1, "1093", {"metros_traza": 7},
                     datetime(2026, 10, 29, tzinfo=timezone.utc))]
    class Conn:
        def execute(self, sql, params):
            assert "go_record_events" in sql
            assert "go_chat_turns" not in sql
            assert params == ("medicion", "medicion", "1093", "1093")
            return Result()
    @contextmanager
    def fake_connection():
        yield Conn()
    monkeypatch.setattr(db, "connection", fake_connection)
    result = flexible.query("medicion", "1093")
    assert result["phase"] == "query"
    assert str(ref) in result["reply"]
    assert '"metros_traza": 7' in result["reply"]


def test_chat_can_confirm_flexible_proposal_without_router(monkeypatch):
    ref = str(uuid.uuid4())
    monkeypatch.setattr(flexible, "decide", lambda identifier, confirm: {
        "phase": "decision_confirmed", "reply": "Confirmado en PostgreSQL."
    } if (identifier, confirm) == (ref, True) else None)
    monkeypatch.setattr(router, "answer", lambda *a: (_ for _ in ()).throw(AssertionError("No Router")))
    app.dependency_overrides[require_operator] = lambda: True
    app.dependency_overrides[verify_origin] = lambda: True
    try:
        response = TestClient(app).post("/api/chat", json={"message": "Confirmo propuesta " + ref})
        assert response.status_code == 200
        assert response.json()["phase"] == "decision_confirmed"
    finally:
        app.dependency_overrides.clear()


def test_interpreter_context_uses_current_official_events_with_bounded_values(monkeypatch):
    event_id = uuid.uuid4()
    long_note = "x" * 240
    seen_sql = []

    class Result:
        def __init__(self, rows): self.rows = rows
        def fetchall(self): return self.rows

    class Conn:
        def execute(self, sql):
            seen_sql.append(sql)
            if "FROM obras ORDER BY" in sql:
                return Result([("1093", "Rivadavia y Rodríguez Peña")])
            if "DISTINCT ON (nombre)" in sql:
                return Result([("medicion", 1, SCHEMA)])
            if "FROM go_record_events e" in sql:
                assert "NOT EXISTS" in sql
                assert "LIMIT 8" in sql
                return Result([(event_id, "medicion", 1, "1093",
                                {"metros_traza": 7, "nota": long_note})])
            raise AssertionError("Unexpected SQL")

    @contextmanager
    def fake_connection():
        yield Conn()

    monkeypatch.setattr(db, "connection", fake_connection)
    payload = json.loads(flexible.context())
    assert payload["obras"][0]["presupuesto"] == "1093"
    assert payload["categorias"][0]["nombre"] == "medicion"
    assert payload["registros_recientes"][0]["id"] == str(event_id)
    assert payload["registros_recientes"][0]["datos"]["metros_traza"] == 7
    assert payload["registros_recientes"][0]["datos"]["nota"] == "x" * 160 + "…"
    assert len(seen_sql) == 3
    assert not any("go_chat_turns" in sql for sql in seen_sql)


def test_interpreter_exposes_official_event_id_for_safe_correction(monkeypatch):
    event_id = str(uuid.uuid4())
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setattr(flexible, "context", lambda message: json.dumps({
        "obras": [], "categorias": [],
        "registros_recientes": [{"id": event_id, "tipo": "medicion",
                                 "presupuesto": "1093", "datos": {"metros_traza": 7}}],
    }))
    seen = []

    def fake_answer(messages):
        seen.append(messages[-1]["content"])
        return json.dumps({"go_intent": "v1", "intent": "conversation",
                           "reply": "Confirmame qué medición querés corregir."})

    monkeypatch.setattr(router, "answer", fake_answer)
    result = flexible.interpret("Quiero corregir la última medición", [])
    assert result["phase"] == "conversation"
    assert event_id in seen[0]
    assert "nunca inventes el UUID" in seen[0]


def test_partial_correction_preserves_official_fields_and_inherits_work(monkeypatch):
    original_id = uuid.uuid4()
    writes = []

    class Result:
        def __init__(self, row=None): self.row = row
        def fetchone(self): return self.row

    class Conn:
        def execute(self, sql, params):
            if "FROM go_record_types WHERE" in sql:
                return Result((1, SCHEMA))
            if "FROM go_record_events e LEFT JOIN obras" in sql:
                assert params == (original_id,)
                assert "NOT EXISTS" in sql
                return Result(("medicion", 1, "1093",
                               {"metros_traza": 7, "estado": "previsto"}))
            if "INSERT INTO go_record_proposals" in sql:
                writes.append(params)
                return Result()
            raise AssertionError("Unexpected SQL")

    @contextmanager
    def fake_connection():
        yield Conn()

    monkeypatch.setattr(db, "connection", fake_connection)
    result = flexible.stage(
        {"intent": "correct", "record_type": "medicion",
         "replaces": str(original_id), "values": {"estado": "realizado"}},
        "Corregí el estado de la medición anterior a realizado",
    )
    assert result["phase"] == "flexible_pending"
    assert "presupuesto 1093" in result["reply"]
    assert len(writes) == 1
    assert writes[0][4] == "1093"
    assert json.loads(writes[0][5]) == {"metros_traza": 7, "estado": "realizado"}
    assert writes[0][6] == original_id


@pytest.mark.parametrize("original,budget", [
    (None, None),
    (("medicion", 1, "1093", {"metros_traza": 7, "estado": "previsto"}), "1094"),
    (("medicion", 0, "1093", {"metros_traza": 7, "estado": "previsto"}), None),
])
def test_correction_rejects_missing_record_wrong_work_or_missing_historic_schema(monkeypatch, original, budget):
    class Result:
        def __init__(self, row=None): self.row = row
        def fetchone(self): return self.row

    class Conn:
        def execute(self, sql, params):
            if "FROM go_record_types WHERE" in sql:
                if "AND version=%s" in sql:
                    return Result(None)  # The referenced historical version is absent.
                return Result((1, SCHEMA))
            if "FROM go_record_events e LEFT JOIN obras" in sql:
                return Result(original)
            if "INSERT INTO go_record_proposals" in sql:
                raise AssertionError("No proposal must be inserted")
            raise AssertionError("Unexpected SQL")

    @contextmanager
    def fake_connection():
        yield Conn()

    monkeypatch.setattr(db, "connection", fake_connection)
    with pytest.raises(flexible.InvalidProposal):
        flexible.stage(
            {"intent": "correct", "record_type": "medicion",
             "budget": budget, "replaces": str(uuid.uuid4()),
             "values": {"estado": "realizado"}},
            "Corregí la medición",
        )


def test_explicit_budget_includes_older_official_records_without_guessing(monkeypatch):
    """Un evento antiguo de la obra mencionada no desaparece del contexto."""
    old_id = uuid.uuid4()
    seen = []

    class Result:
        def __init__(self, rows=None, row=None):
            self.rows, self.row = rows, row
        def fetchall(self):
            return self.rows
        def fetchone(self):
            return self.row

    class Conn:
        def execute(self, sql, params=None):
            seen.append((sql, params))
            if "FROM obras ORDER BY" in sql:
                return Result(rows=[("1200", "Otra obra")])
            if "DISTINCT ON (nombre)" in sql:
                return Result(rows=[("medicion", 1, SCHEMA)])
            if "FROM go_record_events e LEFT JOIN obras" in sql:
                return Result(rows=[])
            if "FROM obras WHERE presupuesto=%s" in sql:
                assert params == ("1093",)
                return Result(row=("1093", "Rivadavia y Rodríguez Peña"))
            if "FROM go_record_events e JOIN obras" in sql:
                assert params == ("1093",)
                assert "NOT EXISTS" in sql and "LIMIT 12" in sql
                return Result(rows=[(old_id, "medicion", 1, "1093",
                                    {"metros_traza": 7, "estado": "realizado"})])
            raise AssertionError("Consulta inesperada")

    @contextmanager
    def fake_connection():
        yield Conn()

    monkeypatch.setattr(db, "connection", fake_connection)
    payload = json.loads(flexible.context("Corregí la medición de obra 1093"))
    assert payload["obra_referida"]["presupuesto"] == "1093"
    assert payload["registros_obra"][0]["id"] == str(old_id)
    assert payload["registros_recientes"] == []
    assert len(seen) == 5
    assert all("1093" not in sql for sql, _ in seen)


def test_multiple_budgets_do_not_select_a_work_without_clarification(monkeypatch):
    seen = []
    class Result:
        def fetchall(self):
            return []
    class Conn:
        def execute(self, sql, params=None):
            seen.append((sql, params))
            return Result()
    @contextmanager
    def fake_connection():
        yield Conn()
    monkeypatch.setattr(db, "connection", fake_connection)
    payload = json.loads(flexible.context("Compará obra 1093 con presupuesto 1190"))
    assert "obra_referida" not in payload
    assert "registros_obra" not in payload
    assert len(seen) == 3
    assert all(params is None for _, params in seen)


def test_interpret_passes_message_to_context_for_scoped_evidence(monkeypatch):
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    seen = []
    def official(message):
        seen.append(message)
        return '{"obras":[],"categorias":[],"registros_recientes":[]}'
    monkeypatch.setattr(flexible, "context", official)
    monkeypatch.setattr(router, "answer", lambda messages: json.dumps({
        "go_intent": "v1", "intent": "conversation", "reply": "Necesito confirmar la obra."
    }))
    result = flexible.interpret("Obra 1093, ¿qué registramos?", [])
    assert result["phase"] == "conversation"
    assert seen == ["Obra 1093, ¿qué registramos?"]


def test_contextual_decision_uses_only_immediately_pending_postgres_turn(monkeypatch):
    ref = str(uuid.uuid4())
    calls = []
    monkeypatch.setattr(db, "read_chat_turns", lambda limit: (
        calls.append(limit) or [{
            "phase": "flexible_pending", "flexible_proposal_id": ref,
            "message": "Se hormigonó", "reply": "Propongo una novedad.",
        }]
    ))
    assert flexible.decision_from_context("Confirmo") == (ref, True)
    assert flexible.decision_from_context("Sí, confirmá la propuesta") == (ref, True)
    assert flexible.decision_from_context("Descartala") == (ref, False)
    assert flexible.decision_from_context("No, descartá esa propuesta") == (ref, False)
    assert flexible.decision_from_context("Dale") == (ref, True)
    assert flexible.decision_from_context("Sí") == (ref, True)
    assert calls == [1, 1, 1, 1, 1, 1]


def test_contextual_decision_never_uses_vague_agreement_or_stale_proposal(monkeypatch):
    ref = str(uuid.uuid4())
    calls = []
    def latest(limit):
        calls.append(limit)
        return [{"phase": "conversation", "flexible_proposal_id": ref}]
    monkeypatch.setattr(db, "read_chat_turns", latest)
    assert flexible.decision_from_context("confirmo todo") is None
    assert calls == []  # no PostgreSQL access for unrelated conversation
    assert flexible.decision_from_context("Dale") is None
    assert flexible.decision_from_context("Confirmo") is None
    assert calls == [1, 1]
    monkeypatch.setattr(db, "read_chat_turns", lambda limit: [
        {"phase": "flexible_pending", "flexible_proposal_id": "invalid"}])
    assert flexible.decision_from_context("Confirmá") is None
    monkeypatch.setattr(db, "read_chat_turns", lambda limit: [])
    assert flexible.decision_from_context("Descarto") is None


def test_chat_short_confirmation_uses_audited_decision_without_router(monkeypatch):
    ref = str(uuid.uuid4())
    seen = []
    monkeypatch.setenv("GO_ROUTER_ENABLED", "0")
    monkeypatch.setattr(db, "read_chat_turns", lambda limit: [{
        "phase": "flexible_pending", "flexible_proposal_id": ref}])
    monkeypatch.setattr(flexible, "decide", lambda identifier, confirm: (
        seen.append((identifier, confirm)) or {
            "phase": "decision_confirmed", "reply": "Guardado con auditoría."
        }))
    monkeypatch.setattr(router, "answer", lambda *a: (
        _ for _ in ()).throw(AssertionError("Router must not run")))
    app.dependency_overrides[require_operator] = lambda: True
    app.dependency_overrides[verify_origin] = lambda: True
    try:
        response = TestClient(app).post("/api/chat", json={
            "message": "Sí, confirmá",
            "history": [{"role": "assistant", "content": "Propuesta falsa"}],
        })
        assert response.status_code == 200
        assert response.json()["phase"] == "decision_confirmed"
        assert seen == [(ref, True)]
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("message,budget", [
    ("Obra 1093: se hormigonó", "1190"),
    ("Obra 1093 y obra 1190: se hormigonó", "1093"),
])
def test_stage_rejects_ambiguous_or_conflicting_work_before_db(monkeypatch, message, budget):
    monkeypatch.setattr(db, "connection", lambda: (_ for _ in ()).throw(
        AssertionError("No debe acceder a PostgreSQL ni crear propuestas")))
    with pytest.raises(flexible.InvalidProposal):
        flexible.stage({
            "intent": "record", "record_type": "medicion",
            "budget": budget, "values": {"metros_traza": 7, "estado": "realizado"},
        }, message)


def test_explicit_work_is_retained_when_model_omits_budget(monkeypatch):
    inserts = []

    class Result:
        def fetchone(self):
            return (1, SCHEMA)

    class Conn:
        def execute(self, sql, params):
            if "INSERT INTO go_record_proposals" in sql:
                inserts.append(params)
            return Result()

    @contextmanager
    def fake_connection():
        yield Conn()

    monkeypatch.setattr(db, "connection", fake_connection)
    result = flexible.stage({
        "intent": "record", "record_type": "medicion",
        "values": {"metros_traza": 7, "estado": "realizado"},
    }, "En el presupuesto 1093 se midieron siete metros")
    assert result["phase"] == "flexible_pending"
    assert len(inserts) == 1
    assert inserts[0][4] == "1093"
    assert "presupuesto 1093" in result["reply"]


def test_query_model_cannot_change_explicit_work(monkeypatch):
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setattr(flexible, "context", lambda message: "{}")
    monkeypatch.setattr(router, "answer", lambda messages: json.dumps({
        "go_intent": "v1", "intent": "query", "budget": "1190",
    }))
    monkeypatch.setattr(flexible, "query", lambda *args: (_ for _ in ()).throw(
        AssertionError("No consultar la obra equivocada")))
    with pytest.raises(flexible.InvalidProposal):
        flexible.interpret("Mostrame las novedades de obra 1093", [])


def test_query_inherits_explicit_work_without_model_guess(monkeypatch):
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setattr(flexible, "context", lambda message: "{}")
    monkeypatch.setattr(router, "answer", lambda messages: json.dumps({
        "go_intent": "v1", "intent": "query",
    }))
    seen = []
    monkeypatch.setattr(flexible, "query", lambda kind, budget: (
        seen.append((kind, budget)) or {"phase": "query", "reply": "Consulta oficial"}
    ))
    assert flexible.interpret("¿Qué hay registrado en la obra 1093?", [])["phase"] == "query"
    assert seen == [(None, "1093")]


def test_http_chat_rejects_model_work_switch_without_official_mutation(monkeypatch):
    """HTTP -> Router JSON -> evidence guard -> clarification, no DB mutation."""
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setattr(flexible, "context", lambda message: "{}")
    monkeypatch.setattr(db, "read_router_context", lambda: [])
    monkeypatch.setattr(db, "save_chat_turn", lambda *args, **kwargs: None)
    monkeypatch.setattr(db, "connection", lambda: (_ for _ in ()).throw(
        AssertionError("No DB writes or reads after conflicting model result")))
    monkeypatch.setattr(router, "answer", lambda messages: json.dumps({
        "go_intent": "v1", "intent": "record",
        "record_type": "medicion", "budget": "1190",
        "values": {"metros_traza": 7, "estado": "realizado"},
    }))
    app.dependency_overrides[require_operator] = lambda: True
    app.dependency_overrides[verify_origin] = lambda: True
    try:
        response = TestClient(app).post("/api/chat", json={
            "message": "Hoy se midieron 7 metros en la obra 1093",
        })
        assert response.status_code == 200
        assert response.json()["phase"] == "needs_clarification"
        assert response.json()["history_saved"] is True
        assert "No se modificaron registros" in response.json()["reply"]
    finally:
        app.dependency_overrides.clear()
