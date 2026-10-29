"""Prueba PostgreSQL real del motor flexible, sin inferencias y con ROLLBACK obligatorio.

No imprime credenciales, SQL, contenido laboral ni datos del usuario.
"""
import os
import sys
import uuid
from contextlib import contextmanager

import psycopg
from go_ute import db, flexible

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
        PHASE = 'record_confirm'
        if flexible.decide(draft["proposal_id"], True)["phase"] != "decision_confirmed":
            raise RuntimeError("record_failed")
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
