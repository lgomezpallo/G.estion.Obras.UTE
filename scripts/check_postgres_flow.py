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
        from go_ute import attachments, db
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
            audit = conn.execute(
                "SELECT phase,reply FROM go_chat_turns WHERE proposal_id=%s",
                (work_proposal,),
            ).fetchall()
            if len(audit) != 1 or audit[0] != ("decision_confirmed", result):
                raise RuntimeError("registration_decision_not_in_history")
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
            movement_audit = conn.execute(
                "SELECT phase FROM go_chat_turns WHERE proposal_id=%s",
                (movement_proposal,),
            ).fetchall()
            if movement_audit != [("decision_confirmed",)]:
                raise RuntimeError("movement_decision_not_in_history")
            count = conn.execute(
                "SELECT COUNT(*) FROM movimientos WHERE propuesta_id=%s",
                (movement_proposal,),
            ).fetchone()[0]
            if count != 1:
                raise RuntimeError("duplicate_movement")

            stage = "attachments"
            # Misma conexión/transacción que el chat: nada queda persistido.
            # Nunca se imprimen nombres, contenidos, hashes ni identificadores.
            pdf = b"%PDF-1.7\nprivate fixture"
            pending_attachment = attachments.stage(pdf, "permiso.pdf")
            attachment_id = pending_attachment["id"]
            pending_row = conn.execute(
                "SELECT estado,contenido,presupuesto FROM go_adjuntos WHERE id=%s",
                (attachment_id,),
            ).fetchone()
            if pending_row != ("pendiente", pdf, None):
                raise RuntimeError("attachment_not_staged")
            confirmed = attachments.decide(attachment_id, True, budget)
            if confirmed.get("phase") != "attachment_saved":
                raise RuntimeError("attachment_not_confirmed")
            saved_row = conn.execute(
                "SELECT estado,presupuesto,contenido FROM go_adjuntos WHERE id=%s",
                (attachment_id,),
            ).fetchone()
            if saved_row != ("confirmado", budget, pdf):
                raise RuntimeError("attachment_association_not_saved")
            if attachments.decide(attachment_id, True, budget).get("phase") != "attachment_resolved":
                raise RuntimeError("attachment_duplicate_not_rejected")

            discarded_attachment = attachments.stage(
                b"\x89PNG\r\n\x1a\nprivate fixture", "foto.png"
            )
            discarded_id = discarded_attachment["id"]
            if attachments.decide(discarded_id, False).get("phase") != "attachment_discarded":
                raise RuntimeError("attachment_not_discarded")
            discarded_row = conn.execute(
                "SELECT estado,contenido FROM go_adjuntos WHERE id=%s",
                (discarded_id,),
            ).fetchone()
            if discarded_row != ("descartado", None):
                raise RuntimeError("attachment_bytes_not_erased")

            stage = "rollback"
            conn.rollback()
            # Confirmar desde una nueva transacción que no quedaron filas.
            checks = (
                ("SELECT EXISTS (SELECT 1 FROM obras WHERE id=%s)", work_id),
                ("SELECT EXISTS (SELECT 1 FROM propuestas WHERE id=%s)", work_proposal),
                ("SELECT EXISTS (SELECT 1 FROM propuestas WHERE id=%s)", movement_proposal),
                ("SELECT EXISTS (SELECT 1 FROM movimientos WHERE propuesta_id=%s)", movement_proposal),
                ("SELECT EXISTS (SELECT 1 FROM go_adjuntos WHERE id=%s)", attachment_id),
                ("SELECT EXISTS (SELECT 1 FROM go_adjuntos WHERE id=%s)", discarded_id),
                ("SELECT EXISTS (SELECT 1 FROM go_chat_turns WHERE proposal_id=%s)", work_proposal),
                ("SELECT EXISTS (SELECT 1 FROM go_chat_turns WHERE proposal_id=%s)", movement_proposal),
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
