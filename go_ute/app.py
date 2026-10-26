"""Servidor inicial de G.O. No exponerlo a Internet hasta implementar sesiones."""
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from .web import HTML
from .workflow import detect_note
from .queries import work_query

app = FastAPI(title="Gestión de Obras UTE", docs_url=None, redoc_url=None)

class ChatMessage(BaseModel):
    message: str = Field(min_length=1, max_length=4000)

@app.get("/health")
def health():
    return {"ok":True,"service":"go-ute","mode":"prototype"}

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
def chat(body: ChatMessage):
    # Prototipo deliberadamente sin persistencia: no simular confirmaciones.
    q=work_query(body.message)
    if q: return {"reply":f"Identifiqué una consulta de la obra {q}, pero PostgreSQL todavía no está conectado. No puedo asegurar su historial.","phase":"database_pending"}
    candidate=detect_note(body.message)
    if candidate: return {"reply":f"Detecté una posible novedad para la obra {candidate['presupuesto']} ({candidate['tipo']}, {candidate['estado']}, {candidate['fecha']}). Todavía no se guardó: falta activar confirmación y PostgreSQL.","phase":"pending"}
    return {"reply":"La interfaz está funcionando, pero el Router aún no está conectado a este servicio. No voy a inventar información.","phase":"router_pending"}
