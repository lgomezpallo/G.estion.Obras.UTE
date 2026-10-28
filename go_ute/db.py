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

def decide(ref:str,approve:bool)->str:
    uuid.UUID(ref)
    with connection() as conn:
        row=conn.execute("SELECT presupuesto,tipo,estado,fecha,descripcion,situacion FROM propuestas WHERE id=%s FOR UPDATE",(ref,)).fetchone()
        if not row: return "No encuentro esa propuesta."
        presupuesto,tipo,estado,fecha,descripcion,situacion=row
        if situacion!="pendiente": return "La propuesta ya fue resuelta; no se duplicó ningún movimiento."
        if not approve:
            conn.execute("UPDATE propuestas SET situacion='descartada' WHERE id=%s",(ref,))
            return "Propuesta descartada, sin modificar obras."
        if tipo=="alta_obra":
            created=conn.execute(
                "INSERT INTO obras (presupuesto,direccion) VALUES (%s,%s) "
                "ON CONFLICT (presupuesto) DO NOTHING RETURNING id",
                (presupuesto,descripcion)).fetchone()
            if not created:
                conn.execute("UPDATE propuestas SET situacion='descartada' WHERE id=%s",(ref,))
                return f"La obra {presupuesto} ya estaba registrada. No se duplicó."
            conn.execute("UPDATE propuestas SET situacion='confirmada' WHERE id=%s",(ref,))
            return f"Obra {presupuesto} registrada en {descripcion}. Todavía no tiene movimientos confirmados."
        obra=conn.execute("SELECT id FROM obras WHERE presupuesto=%s",(presupuesto,)).fetchone()
        if not obra: return "La obra no existe todavía. Primero debe registrarse y confirmarse su identidad."
        conn.execute("INSERT INTO movimientos (obra_id,propuesta_id,fecha,tipo,estado,descripcion) VALUES (%s,%s,%s,%s,%s,%s)",
            (obra[0],ref,fecha,tipo,estado,descripcion))
        conn.execute("UPDATE propuestas SET situacion='confirmada' WHERE id=%s",(ref,))
        return f"Confirmado y guardado en obra {presupuesto}: {tipo} ({estado}, {fecha})."
