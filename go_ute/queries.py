"""Consultas verificables de obras: no se responde desde memoria del modelo."""
from __future__ import annotations
import re
_WORK = re.compile(r'\b(?:obra|pto\.?|presupuesto|la)\s*(?:n[°ºo.]?\s*)?(\d{3,6})\b', re.I)
_QUERY = re.compile(r'\b(?:qu[eé]\s+(?:se\s+)?(?:hizo|hicieron|pas[oó]|trabajos|movimientos|novedades)|historial|estado|[uú]ltim[oa]s?\s+(?:trabajos|movimientos|novedades)|mostr[aá](?:me)?|consult[aá]|resum[eí]n|registrad[oa]s?)\b', re.I)

def work_query(text: str) -> str | None:
    m = _WORK.search(text)
    return m.group(1) if m and _QUERY.search(text) else None

def answer_work_query(conn, presupuesto: str) -> str:
    row = conn.execute('SELECT id,direccion FROM obras WHERE presupuesto=%s',(presupuesto,)).fetchone()
    if not row:
        return f'No encuentro la obra {presupuesto} en la base de G.O. No voy a inventar su historial.'
    movements = conn.execute('SELECT fecha,tipo,estado,descripcion FROM movimientos WHERE obra_id=%s ORDER BY fecha DESC,id DESC LIMIT 20',(row[0],)).fetchall()
    if not movements:
        return f'Obra {presupuesto} — {row[1]}. Está registrada, pero todavía no tiene movimientos confirmados.'
    lines = [f'Obra {presupuesto} — {row[1]}. Últimos movimientos confirmados:']
    for fecha,tipo,estado,descripcion in movements:
        lines.append(f'- {fecha.isoformat()} · {estado} · {tipo}: {descripcion}')
    if len(movements)==20:
        lines.append('Se muestran solo los últimos 20 movimientos.')
    return '\n'.join(lines)
