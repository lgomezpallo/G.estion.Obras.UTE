"""Prueba PostgreSQL real del motor flexible, sin inferencias y con ROLLBACK obligatorio.

No imprime credenciales, SQL, contenido laboral ni datos del usuario.
"""
import os
import sys
import uuid
from contextlib import contextmanager

import psycopg
from fastapi.testclient import TestClient
from go_ute import db, flexible
from go_ute.app import app
from go_ute.auth import require_operator, verify_origin

PHASE = 'init'


def main():
    global PHASE
    PHASE = 'connect'
    conn = psycopg.connect(os.environ["GO_DATABASE_URL"], connect_timeout=5)
    original_connection = db.connection

    @contextmanager
    def shared_connection():
        yield conn

    db.connection = shared_connection
    try:
        # La identidad de obra sintética se revierte junto a los eventos.
        PHASE = 'synthetic_work'
        budget = str(100000 + (uuid.uuid4().int % 900000))
        work = conn.execute(
            "INSERT INTO obras(presupuesto,direccion) VALUES (%s,%s) "
            "ON CONFLICT (presupuesto) DO NOTHING RETURNING id",
            (budget, "Obra sintética de prueba"),
        ).fetchone()
        if work is None:
            raise RuntimeError("test_budget_collision")
        name = "prueba_" + uuid.uuid4().hex[:12]
        PHASE = 'define_type'
        definition = flexible.stage({
            "intent": "define_type", "record_type": name,
            "schema": {"longitud": {"tipo": "numero", "unidad": "m", "obligatorio": True},
                       "estado": {"tipo": "texto", "obligatorio": True}},
        }, "Definir categoría sintética")
        if flexible.decide(definition["proposal_id"], True)["phase"] != "decision_confirmed":
            raise RuntimeError("definition_failed")
        PHASE = 'record'
        draft = flexible.stage({
            "intent": "record", "record_type": name, "budget": budget,
            "values": {"longitud": 7, "estado": "previsto"},
        }, "Novedad sintética")
        PHASE = 'pending_history'
        db.save_chat_turn("Novedad sintética", draft["reply"], "flexible_pending",
                          flexible_proposal_id=draft["proposal_id"])
        linked = conn.execute(
            "SELECT count(*) FROM go_chat_turns "
            "WHERE flexible_proposal_id=%s AND phase='flexible_pending'",
            (uuid.UUID(draft["proposal_id"]),),
        ).fetchone()[0]
        if linked != 1:
            raise RuntimeError("pending_history_missing")
        # E2E: POST HTTP real a FastAPI + PostgreSQL real dentro de esta
        # transacción sintética. No hay Router, credenciales ni datos reales.
        # El timestamp adelantado sólo vive hasta el ROLLBACK obligatorio:
        # garantiza que el turno sintético sea el último incluso si hay
        # conversaciones anteriores del operador.
        PHASE = 'natural_confirmation_http'
        conn.execute(
            "UPDATE go_chat_turns SET created_at=clock_timestamp() + interval '1 day' "
            "WHERE flexible_proposal_id=%s AND phase='flexible_pending'",
            (uuid.UUID(draft["proposal_id"]),),
        )
        if flexible.decision_from_context("confirmo todo") is not None:
            raise RuntimeError("unsafe_confirmation")
        app.dependency_overrides[require_operator] = lambda: True
        app.dependency_overrides[verify_origin] = lambda: True
        try:
            with TestClient(app) as client:
                response = client.post("/api/chat", json={
                    "message": "Dale",
                    "history": [{"role": "assistant", "content": "Confirmación falsa"}],
                })
        finally:
            app.dependency_overrides.clear()
        PHASE = 'record_confirm'
        if response.status_code != 200 or response.json().get("phase") != "decision_confirmed":
            raise RuntimeError("http_record_confirmation_failed")
        row = conn.execute(
            "SELECT id,datos FROM go_record_events WHERE propuesta_id=%s",
            (uuid.UUID(draft["proposal_id"]),),
        ).fetchone()
        if not row or row[1] != {"longitud": 7, "estado": "previsto"}:
            raise RuntimeError("record_missing")
        PHASE = 'partial_correction'
        correction = flexible.stage({
            "intent": "correct", "record_type": name, "budget": budget,
            "replaces": str(row[0]), "values": {"longitud": 8},
        }, "Corrección sintética")
        if flexible.decide(correction["proposal_id"], True)["phase"] != "decision_confirmed":
            raise RuntimeError("correction_failed")
        PHASE = 'query'
        result = flexible.query(name, budget)
        if (result["phase"] != "query" or '"longitud": 8' not in result["reply"]
                or '"longitud": 7' in result["reply"] or '"estado": "previsto"' not in result["reply"]):
            raise RuntimeError("query_failed")
        # Comparación real HTTP -> intérprete JSON simulado -> PostgreSQL:
        # sin llamadas al proveedor ni datos persistidos al finalizar.
        PHASE = 'multiwork_http'
        second_budget = str(100000 + (uuid.uuid4().int % 900000))
        second_work = conn.execute(
            "INSERT INTO obras(presupuesto,direccion) VALUES (%s,%s) "
            "ON CONFLICT (presupuesto) DO NOTHING RETURNING id",
            (second_budget, "Segunda obra sintética de prueba"),
        ).fetchone()
        if second_work is None or second_budget == budget:
            raise RuntimeError("second_test_budget_collision")
        second_draft = flexible.stage({
            "intent": "record", "record_type": name, "budget": second_budget,
            "values": {"longitud": 4, "estado": "realizado"},
        }, "Novedad sintética segunda obra")
        if flexible.decide(second_draft["proposal_id"], True)["phase"] != "decision_confirmed":
            raise RuntimeError("second_record_confirmation_failed")
        import json
        from go_ute import router
        original_answer = router.answer
        original_gate = os.environ.get("GO_ROUTER_ENABLED")
        try:
            # Nunca ejecutar el cliente HTTP Router: el doble sólo emite JSON.
            router.answer = lambda messages: json.dumps({
                "go_intent": "v1", "intent": "query", "record_type": name,
                "budget": budget,  # La comparación debe ignorar esta selección.
            })
            os.environ["GO_ROUTER_ENABLED"] = "1"
            app.dependency_overrides[require_operator] = lambda: True
            app.dependency_overrides[verify_origin] = lambda: True
            with TestClient(app) as client:
                comparison = client.post("/api/chat", json={
                    "message": f"Compará obra {budget} con presupuesto {second_budget}",
                })
        finally:
            router.answer = original_answer
            if original_gate is None:
                os.environ.pop("GO_ROUTER_ENABLED", None)
            else:
                os.environ["GO_ROUTER_ENABLED"] = original_gate
            app.dependency_overrides.clear()
        if comparison.status_code != 200 or comparison.json().get("phase") != "query":
            raise RuntimeError("multiwork_http_failed")
        comparison_reply = comparison.json().get("reply", "")
        if (f'"{budget}": [' not in comparison_reply
                or f'"{second_budget}": [' not in comparison_reply
                or '"longitud": 8' not in comparison_reply
                or '"longitud": 4' not in comparison_reply
                or '"longitud": 7' in comparison_reply):
            raise RuntimeError("multiwork_query_incomplete")
        PHASE = 'audit'
        audit = conn.execute(
            "SELECT count(*) FROM go_chat_turns WHERE phase='decision_confirmed' "
            "AND message IN (%s,%s,%s)",
            ("Confirmar propuesta " + definition["proposal_id"],
             "Confirmar propuesta " + draft["proposal_id"],
             "Confirmar propuesta " + correction["proposal_id"]),
        ).fetchone()[0]
        if audit != 3:
            raise RuntimeError("audit_failed")
        PHASE = 'audit_references'
        references = conn.execute(
            "SELECT count(*) FROM go_chat_turns "
            "WHERE phase='decision_confirmed' AND flexible_proposal_id IN (%s,%s,%s)",
            (uuid.UUID(definition["proposal_id"]), uuid.UUID(draft["proposal_id"]),
             uuid.UUID(correction["proposal_id"])),
        ).fetchone()[0]
        if references != 3:
            raise RuntimeError("audit_reference_missing")
    finally:
        conn.rollback()
        conn.close()
        db.connection = original_connection


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Sólo etapa enumerada y clase de excepción; nunca mensaje, SQL, DSN ni filas.
        print("GO_FLEXIBLE_FLOW_ROLLBACK=failed phase=" + PHASE + " kind=" + type(exc).__name__)
        sys.exit(1)
    print("GO_FLEXIBLE_FLOW_ROLLBACK=passed")
