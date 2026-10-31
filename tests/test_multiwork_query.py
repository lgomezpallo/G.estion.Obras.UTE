"""Comparaciones conversacionales: solo obras explícitas, sin mutaciones ni Router real."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import uuid

import pytest

from go_ute import db, flexible, router


def test_interpret_compares_two_explicit_works_without_model_work_selection(monkeypatch):
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setattr(flexible, "context", lambda message: "{}")
    monkeypatch.setattr(router, "answer", lambda messages: json.dumps({
        "go_intent": "v1", "intent": "query",
        "record_type": "medicion", "budget": "9999",
    }))
    seen = []
    monkeypatch.setattr(flexible, "query_many", lambda kind, budgets: (
        seen.append((kind, budgets)) or {"phase": "query", "reply": "Comparación oficial"}
    ))
    result = flexible.interpret("Compará las mediciones de obra 1093 y presupuesto 1190", [])
    assert result["phase"] == "query"
    assert seen == [("medicion", ["1093", "1190"])]


def test_query_many_reads_current_official_events_per_work(monkeypatch):
    event_id = uuid.uuid4()
    seen = []
    class Result:
        def fetchall(self):
            return [(event_id, "medicion", 1, "1093",
                     {"metros_traza": 7}, datetime(2026, 10, 30, tzinfo=timezone.utc))]
    class Conn:
        def execute(self, sql, params):
            seen.append((sql, params))
            return Result()
    @contextmanager
    def connection():
        yield Conn()
    monkeypatch.setattr(db, "connection", connection)
    result = flexible.query_many("medicion", ["1190", "1093", "1093"])
    assert result["phase"] == "query"
    assert str(event_id) in result["reply"]
    assert '"1190": []' in result["reply"]
    assert '"1093": [' in result["reply"]
    assert len(seen) == 1
    sql, params = seen[0]
    assert "NOT EXISTS" in sql
    assert "ROW_NUMBER()" in sql
    assert "posicion<=12" in sql
    assert params == (["1093", "1190"], "medicion", "medicion")


@pytest.mark.parametrize("budgets", [
    ["1093"], ["1093", "malicioso"], [str(i) for i in range(100, 109)],
])
def test_query_many_rejects_unsafe_or_unbounded_work_selection(monkeypatch, budgets):
    monkeypatch.setattr(db, "connection", lambda: (_ for _ in ()).throw(
        AssertionError("No consultar PostgreSQL")))
    with pytest.raises(flexible.InvalidProposal):
        flexible.query_many(None, budgets)


def test_multiwork_comparison_never_creates_official_record(monkeypatch):
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setattr(flexible, "context", lambda message: "{}")
    monkeypatch.setattr(router, "answer", lambda messages: json.dumps({
        "go_intent": "v1", "intent": "record", "record_type": "medicion",
        "budget": "1093", "values": {"metros_traza": 7},
    }))
    monkeypatch.setattr(db, "connection", lambda: (_ for _ in ()).throw(
        AssertionError("No crear propuestas con múltiples obras")))
    with pytest.raises(flexible.InvalidProposal):
        flexible.interpret("Registrá medición de obra 1093 y obra 1190", [])
