"""Servidor inicial de G.O. No exponerlo a Internet hasta implementar sesiones."""
from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from .web import HTML
from .workflow import detect_note
from .queries import work_query, answer_work_query
from .security import require_operator
from . import db, router
from .readiness import inspect_configuration, inspect_database

app = FastAPI(title="Gestión de Obras UTE", docs_url=None, redoc_url=None)

class ChatMessage(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    history: list[dict[str,str]] = Field(default_factory=list)

class Decision(BaseModel):
    proposal_id: str
    confirm: bool

@app.get("/health")
def health():
    return {"ok":True,"service":"go-ute","mode":"prototype"}

@app.get("/api/readiness")
def readiness(authorized=Depends(require_operator)):
    config=inspect_configuration()
    try:
        database=inspect_database()
    except Exception:
        database={"database_reachable":False,"tables_ready":False}
    return {"ready": config["database_configured"] and config["router_configured"] and database["tables_ready"] and config["production_auth_ready"],
            "configuration":config,"database":database}

@app.get("/", response_class=HTMLResponse)
def index():
    return HTML

@app.get("/manifest.webmanifest")
def manifest():
    return JSONResponse({"name":"Gestión de Obras UTE","short_name":"G.O. UTE","start_url":"/","display":"standalone","theme_color":"#142235","background_color":"#101923","icons":[]},media_type="application/manifest+json")

@app.get("/sw.js")
def serviceworker():
    return Response("self.addEventListener('install',e=>self.skipWaiting());self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));",media_type="application/javascript")

@app.post("/api/chat")
def chat(body: ChatMessage, authorized=Depends(require_operator)):
    budget=work_query(body.message)
    if budget:
        try:
            with db.connection() as conn:
                return {"reply":answer_work_query(conn,budget),"phase":"query"}
        except Exception:
            return {"reply":"No pude consultar PostgreSQL. No voy a inventar un historial.","phase":"database_unavailable"}
    candidate=detect_note(body.message)
    if candidate:
        try:
            ref=db.propose(candidate)
        except Exception:
            return {"reply":"No pude guardar la propuesta. No hay cambios en los registros.","phase":"database_unavailable"}
        return {"reply":f"Propongo registrar para obra {candidate['presupuesto']}: {candidate['tipo']} ({candidate['estado']}, {candidate['fecha']}). Identificador: {ref}. Todavía no hay cambios.","phase":"pending","proposal_id":ref}
    history=[{"role":x.get("role"),"content":x.get("content")} for x in body.history[-12:] if x.get("role") in ("user","assistant") and isinstance(x.get("content"),str)]
    try:
        return {"reply":router.answer(history+[{"role":"user","content":body.message}]),"phase":"conversation"}
    except router.RouterUnavailable:
        return {"reply":"El Router no está disponible. No se modificaron datos.","phase":"router_unavailable"}

@app.post("/api/proposals/decision")
def decision(body: Decision, authorized=Depends(require_operator)):
    try:
        return {"reply":db.decide(body.proposal_id,body.confirm)}
    except ValueError:
        return {"reply":"Identificador inválido."}
    except Exception:
        return {"reply":"Falló PostgreSQL; verificá el estado antes de reintentar."}
