"""Reconocimiento conservador de novedades; no inventa identificadores ni fechas."""
from __future__ import annotations
import re
from datetime import date, timedelta

_BUDGET = re.compile(r'(?<!\d)(?:obra|presupuesto|pto\.?|la)\s*(?:n[°ºo.]?\s*)?(\d{3,6})(?!\d)', re.I)
_ACTIONS = [
    (r'\b(excav\w*|excavación)\b', 'excavacion'),
    (r'\b(hormigon\w*|hormigonado)\b', 'hormigonado'),
    (r'\b(rellen\w*|compact\w*)\b', 'relleno'),
    (r'\b(ca(?:ñ|n)er[ií]a|colocaci[oó]n de ca(?:ñ|n)os)\b', 'caneria'),
    (r'\b(finaliz\w*|termin\w*)\b', 'finalizacion'),
    (r'\b(vallad\w*|liberaci[oó]n)\b', 'vallado'),
]
_UNCERTAIN = re.compile(r'\b(quiz[aá]s|tal vez|puede ser|creo que|no s[eé]|parece que)\b', re.I)

_WORK_REGISTRATION = re.compile(
    r'^\\s*registr(?:a|á|ar)\\s+(?:la\\s+)?obra\\s+'
    r'(?:n(?:ro|[úu]mero|[°º])\\.?\\s*)?(\\d{3,6})\\s+'
    r'(?:en|ubicada\\s+en)\\s+(.+?)\\s*
    matches = set(_BUDGET.findall(text))
    if len(matches) != 1 or _UNCERTAIN.search(text):
        return None
    categories = [name for pattern, name in _ACTIONS if re.search(pattern, text, re.I)]
    if len(categories) != 1:
        return None
    lower = text.lower()
    base = today or date.today()
    if re.search(r'\b(pasado mañana)\b', lower):
        when = base + timedelta(days=2)
    elif re.search(r'\b(mañana)\b', lower):
        when = base + timedelta(days=1)
    elif re.search(r'\b(anteayer)\b', lower):
        when = base - timedelta(days=2)
    elif re.search(r'\b(ayer)\b', lower):
        when = base - timedelta(days=1)
    elif re.search(r'\b(hoy)\b', lower):
        when = base
    else:
        return None
    if re.search(r'\b(no se (?:hizo|realiz[oó])|cancelad[oa]|cancel[oó]|cancelaron)\b', lower):
        status = 'cancelado'
    elif re.search(r'\b(mañana|pasado mañana|previst[oa]s?|planea|deber[ií]a|pr[oó]xim[oa])\b', lower):
        status = 'previsto'
    else:
        status = 'realizado'
    return {'presupuesto':next(iter(matches)), 'tipo':categories[0], 'estado':status,
            'fecha':when.isoformat(), 'descripcion':text.strip()}
, re.I
)

def detect_work_registration(text: str, today: date | None = None) -> dict | None:
    """Alta explícita de una única obra, siempre sujeta a confirmación posterior."""
    if _UNCERTAIN.search(text):
        return None
    match = _WORK_REGISTRATION.fullmatch(text)
    if not match:
        return None
    direccion = match.group(2).strip().rstrip(".").strip()
    if not (5 <= len(direccion) <= 160) or not re.search(r'[a-záéíóúüñ]', direccion, re.I):
        return None
    if re.search(r'\\b(?:obra|presupuesto)\\s+\\d{3,6}\\b', direccion, re.I):
        return None
    return {
        'presupuesto': match.group(1), 'tipo': 'alta_obra', 'estado': 'pendiente',
        'fecha': (today or date.today()).isoformat(), 'descripcion': direccion,
    }

def detect_note(text: str, today: date | None = None) -> dict | None:
    matches = set(_BUDGET.findall(text))
    if len(matches) != 1 or _UNCERTAIN.search(text):
        return None
    categories = [name for pattern, name in _ACTIONS if re.search(pattern, text, re.I)]
    if len(categories) != 1:
        return None
    lower = text.lower()
    base = today or date.today()
    if re.search(r'\b(pasado mañana)\b', lower):
        when = base + timedelta(days=2)
    elif re.search(r'\b(mañana)\b', lower):
        when = base + timedelta(days=1)
    elif re.search(r'\b(anteayer)\b', lower):
        when = base - timedelta(days=2)
    elif re.search(r'\b(ayer)\b', lower):
        when = base - timedelta(days=1)
    elif re.search(r'\b(hoy)\b', lower):
        when = base
    else:
        return None
    if re.search(r'\b(no se (?:hizo|realiz[oó])|cancelad[oa]|cancel[oó]|cancelaron)\b', lower):
        status = 'cancelado'
    elif re.search(r'\b(mañana|pasado mañana|previst[oa]s?|planea|deber[ií]a|pr[oó]xim[oa])\b', lower):
        status = 'previsto'
    else:
        status = 'realizado'
    return {'presupuesto':next(iter(matches)), 'tipo':categories[0], 'estado':status,
            'fecha':when.isoformat(), 'descripcion':text.strip()}
