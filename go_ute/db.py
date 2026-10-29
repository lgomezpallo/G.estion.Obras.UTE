"""Persistencia PostgreSQL aislada con propuestas y confirmaciones atómicas."""
import os
import uuid
from contextlib import contextmanager

@contextmanager
def connection():
    import psycopg
    url=os.environ["GO_DATABASE_URL"]
    with psycopg.connect(url,connect_timeout=5) as conn:
        yield conn

SCHEMA="""
CREATE TABLE IF NOT EXISTS obras (
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 presupuesto TEXT NOT NULL UNIQUE,
 direccion TEXT NOT NULL,
 estado TEXT NOT NULL DEFAULT 'sin_confirmar'
);
CREATE TABLE IF NOT EXISTS propuestas (
 id UUID PRIMARY KEY,
 presupuesto TEXT NOT NULL,
 tipo TEXT NOT NULL,
 estado TEXT NOT NULL,
 fecha DATE NOT NULL,
 descripcion TEXT NOT NULL,
 situacion TEXT NOT NULL DEFAULT 'pendiente'
 CHECK (situacion IN ('pendiente','confirmada','descartada')),
 creado TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS movimientos (
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 obra_id UUID NOT NULL REFERENCES obras(id),
 propuesta_id UUID UNIQUE REFERENCES propuestas(id),
 fecha DATE NOT NULL,
 tipo TEXT NOT NULL,
 estado TEXT NOT NULL,
 descripcion TEXT NOT NULL
);
"""

def initialize():
    with connection() as conn:
        conn.execute(SCHEMA)

def propose(data:dict)->str:
    ref=str(uuid.uuid4())
    with connection() as conn:
        conn.execute("INSERT INTO propuestas(id,presupuesto,tipo,estado,fecha,descripcion) VALUES (%s,%s,%s,%s,%s,%s)",
            (ref,data["presupuesto"],data["tipo"],data["estado"],data["fecha"],data["descripcion"]))
    return ref

def _audit_decision(conn, ref: str, confirm: bool, reply: str, phase: str) -> None:
    """Write a confirmed decision to chat history in the SAME transaction.

    This is a conversation/audit entry, never an additional work movement.
    If this write fails, the proposal decision rolls back too.
    """
    conn.execute(
        "INSERT INTO go_chat_turns (message,reply,phase,proposal_id) "
        "VALUES (%s,%s,%s,%s)",
        ("Confirmar propuesta" if confirm else "Descartar propuesta",
         reply, phase, ref),
    )


def decide(ref:str,approve:bool)->str:
    uuid.UUID(ref)
    with connection() as conn:
        row=conn.execute("SELECT presupuesto,tipo,estado,fecha,descripcion,situacion FROM propuestas WHERE id=%s FOR UPDATE",(ref,)).fetchone()
        if not row: return "No encuentro esa propuesta."
        presupuesto,tipo,estado,fecha,descripcion,situacion=row
        if situacion!="pendiente": return "La propuesta ya fue resuelta; no se duplicó ningún movimiento."
        if not approve:
            conn.execute("UPDATE propuestas SET situacion='descartada' WHERE id=%s",(ref,))
            reply = "Propuesta descartada, sin modificar obras."
            _audit_decision(conn, ref, False, reply, "decision_discarded")
            return reply
        if tipo=="alta_obra":
            created=conn.execute(
                "INSERT INTO obras (presupuesto,direccion) VALUES (%s,%s) "
                "ON CONFLICT (presupuesto) DO NOTHING RETURNING id",
                (presupuesto,descripcion)).fetchone()
            if not created:
                conn.execute("UPDATE propuestas SET situacion='descartada' WHERE id=%s",(ref,))
                reply = f"La obra {presupuesto} ya estaba registrada. No se duplicó."
                _audit_decision(conn, ref, True, reply, "decision_discarded")
                return reply
            conn.execute("UPDATE propuestas SET situacion='confirmada' WHERE id=%s",(ref,))
            reply = f"Obra {presupuesto} registrada en {descripcion}. Todavía no tiene movimientos confirmados."
            _audit_decision(conn, ref, True, reply, "decision_confirmed")
            return reply
        obra=conn.execute("SELECT id FROM obras WHERE presupuesto=%s",(presupuesto,)).fetchone()
        if not obra: return "La obra no existe todavía. Primero debe registrarse y confirmarse su identidad."
        conn.execute("INSERT INTO movimientos (obra_id,propuesta_id,fecha,tipo,estado,descripcion) VALUES (%s,%s,%s,%s,%s,%s)",
            (obra[0],ref,fecha,tipo,estado,descripcion))
        conn.execute("UPDATE propuestas SET situacion='confirmada' WHERE id=%s",(ref,))
        reply = f"Confirmado y guardado en obra {presupuesto}: {tipo} ({estado}, {fecha})."
        _audit_decision(conn, ref, True, reply, "decision_confirmed")
        return reply


def save_chat_turn(message: str, reply: str, phase: str, proposal_id: str | None = None,
                   flexible_proposal_id: str | None = None) -> None:
    """Persist a conversation turn, not an official work event.

    Never promote model text to confirmed records. The DB transaction is
    independent of proposals and work movements.
    """
    if not message.strip() or not reply.strip():
        raise ValueError("empty_chat_turn")
    with connection() as conn:
        conn.execute(
            "INSERT INTO go_chat_turns (message,reply,phase,proposal_id,flexible_proposal_id) "
            "VALUES (%s,%s,%s,%s,%s)",
            (message, reply, phase, proposal_id, flexible_proposal_id),
        )


def read_chat_turns(limit: int = 30) -> list[dict]:
    """Recent turns for the authenticated operator, oldest first."""
    limit = max(1, min(int(limit), 50))
    with connection() as conn:
        rows = conn.execute(
            "SELECT message,reply,phase,proposal_id,flexible_proposal_id FROM go_chat_turns "
            "ORDER BY created_at DESC,id DESC LIMIT %s", (limit,),
        ).fetchall()
    return [
        {"message": message, "reply": reply, "phase": phase,
         "proposal_id": str(proposal_id) if proposal_id else None,
         "flexible_proposal_id": str(flexible_proposal_id) if flexible_proposal_id else None}
        for message, reply, phase, proposal_id, flexible_proposal_id in reversed(rows)
    ]


def read_router_context(limit: int = 6) -> list[dict[str, str]]:
    """Build bounded conversational context from PostgreSQL, not client-supplied history.

    The ledger remains authoritative for facts; chat turns provide only dialogue
    continuity. Failed Router/database responses are never replayed as evidence.
    """
    limit = max(1, min(int(limit), 12))
    allowed = {"conversation", "query", "pending", "flexible_pending",
               "decision_confirmed", "decision_discarded"}
    pairs = []
    for turn in read_chat_turns(30):
        message, reply = turn["message"], turn["reply"]
        if (turn["phase"] not in allowed or not isinstance(message, str)
                or not isinstance(reply, str) or not message.strip() or not reply.strip()):
            continue
        pairs.append((message[:600], reply[:900]))
    history = []
    for message, reply in pairs[-limit:]:
        history.extend([{"role": "user", "content": message},
                        {"role": "assistant", "content": reply}])
    return history
