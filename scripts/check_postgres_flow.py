"""Prueba transaccional real del flujo G.O., sin WebAuthn simulado ni Router.

Ejecutar únicamente desde el entorno privado de Oracle. Usa PostgreSQL real,
el mismo parser y las funciones de propuesta/confirmación/consulta de G.O.
Todos los cambios de prueba se revierten antes de informar éxito.
Nunca imprime DSN, filas, identificadores, códigos ni credenciales.
"""
from __future__ import annotations

import os
import secrets
import sys
from contextlib import contextmanager
from datetime import date


def main() -> int:
    stage = "connection"
    try:
        import psycopg
        from go_ute import db
        from go_ute.queries import answer_work_query
        from go_ute.workflow import detect_note, detect_work_registration

        with psycopg.connect(os.environ["GO_DATABASE_URL"], connect_timeout=5) as conn:
            # Esta sustitución es local al proceso de comprobación; no modifica
            # la aplicación, sus endpoints ni las comprobaciones WebAuthn.
            @contextmanager
            def same_transaction():
                yield conn

            db.connection = same_transaction
            conn.execute("SET LOCAL statement_timeout = '5s'")
            conn.execute("SET LOCAL lock_timeout = '2s'")

            stage = "prepare"
            budget = None
            for _ in range(20):
                candidate = str(900000 + secrets.randbelow(100000))
                exists = conn.execute(
                    "SELECT EXISTS (SELECT 1 FROM obras WHERE presupuesto=%s)",
                    (candidate,),
                ).fetchone()[0]
                if not exists:
                    budget = candidate
                    break
            if budget is None:
                raise RuntimeError("no_available_test_budget")

            stage = "proposal"
            today = date.today()
            registration = detect_work_registration(
                f"Registrá la obra {budget} en Calle de Prueba 123", today=today
            )
            if not registration or registration["tipo"] != "alta_obra":
                raise RuntimeError("registration_not_detected")
            work_proposal = db.propose(registration)
            pending = conn.execute(
                "SELECT situacion FROM propuestas WHERE id=%s", (work_proposal,)
            ).fetchone()
            if not pending or pending[0] != "pendiente":
                raise RuntimeError("registration_not_pending")

            stage = "confirmation"
            result = db.decide(work_proposal, True)
            if "registrada" not in result:
                raise RuntimeError("registration_not_confirmed")
            row = conn.execute(
                "SELECT id FROM obras WHERE presupuesto=%s", (budget,)
            ).fetchone()
            if not row:
                raise RuntimeError("work_not_written")
            work_id = row[0]

            stage = "movement"
            note = detect_note(f"Hoy excavaron en la obra {budget}", today=today)
            if not note or note["tipo"] != "excavacion":
                raise RuntimeError("note_not_detected")
            movement_proposal = db.propose(note)
            if "Confirmado y guardado" not in db.decide(movement_proposal, True):
                raise RuntimeError("movement_not_confirmed")
            history = answer_work_query(conn, budget)
            if budget not in history or "excavacion" not in history:
                raise RuntimeError("history_not_available")
            if "ya fue resuelta" not in db.decide(movement_proposal, True):
                raise RuntimeError("duplicate_not_rejected")
            count = conn.execute(
                "SELECT COUNT(*) FROM movimientos WHERE propuesta_id=%s",
                (movement_proposal,),
            ).fetchone()[0]
            if count != 1:
                raise RuntimeError("duplicate_movement")

            stage = "rollback"
            conn.rollback()
            # Confirmar desde una nueva transacción que no quedaron filas.
            checks = (
                ("SELECT EXISTS (SELECT 1 FROM obras WHERE id=%s)", work_id),
                ("SELECT EXISTS (SELECT 1 FROM propuestas WHERE id=%s)", work_proposal),
                ("SELECT EXISTS (SELECT 1 FROM propuestas WHERE id=%s)", movement_proposal),
                ("SELECT EXISTS (SELECT 1 FROM movimientos WHERE propuesta_id=%s)", movement_proposal),
            )
            for query, identifier in checks:
                if conn.execute(query, (identifier,)).fetchone()[0]:
                    raise RuntimeError("rollback_not_clean")

        print("GO_CHAT_PERSISTENCE_ROLLBACK=passed")
        return 0
    except Exception:
        # No publicar excepciones: los errores de conexión podrían incluir DSN.
        print("GO_CHAT_PERSISTENCE_ROLLBACK=failed stage=" + stage)
        return 1


if __name__ == "__main__":
    sys.exit(main())
