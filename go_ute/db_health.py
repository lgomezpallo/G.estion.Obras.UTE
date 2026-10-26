"""Comprobación de lectura de PostgreSQL, sin crear ni modificar tablas."""
from .db import connection

REQUIRED = ("obras", "propuestas", "movimientos")

def inspect_database():
    with connection() as conn:
        rows=conn.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema() AND table_name = ANY(%s)",(list(REQUIRED),)).fetchall()
        present={row[0] for row in rows}
        missing=[name for name in REQUIRED if name not in present]
        if missing:
            raise RuntimeError("Faltan tablas G.O.: "+", ".join(missing))
        for table in REQUIRED:
            conn.execute("SELECT 1 FROM "+table+" LIMIT 0")
    return True
