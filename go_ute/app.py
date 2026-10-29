"""Servidor G.O. con sesiones WebAuthn y persistencia independiente."""
import logging
import os

logger = logging.getLogger(__name__)
from fastapi import FastAPI, Depends, HTTPException, Request, Header
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pathlib import Path
from pydantic import BaseModel, Field
from .web import HTML
from .workflow import detect_note, detect_work_registration
from .queries import work_query, answer_work_query
from .auth import require_operator, verify_origin, new_session
from . import passkeys
from . import db, router, attachments, flexible
from .readiness import inspect_configuration, inspect_database

app = FastAPI(title="Gestión de Obras UTE", docs_url=None, redoc_url=None)

class ChatMessage(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    history: list[dict[str,str]] = Field(default_factory=list)

class PasskeyBootstrap(BaseModel):
    code: str = Field(min_length=24, max_length=256)

class PasskeyCredential(PasskeyBootstrap):
    credential: dict

class PasskeyLogin(BaseModel):
    credential: dict

class Decision(BaseModel):
    proposal_id: str
    confirm: bool

class AttachmentDecision(BaseModel):
    attachment_id: str
    confirm: bool
    presupuesto: str | None = None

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
    return {"ready": config["database_configured"] and config["router_configured"] and database["tables_ready"] and database.get("passkey_enrolled",False) and config["production_auth_ready"],
            "configuration":config,"database":database}

@app.get("/", response_class=HTMLResponse)
def index():
    return HTML

@app.get("/manifest.webmanifest")
def manifest():
    return JSONResponse({"name":"Gestión de Obras UTE","short_name":"G.O. UTE","start_url":"/","display":"standalone","theme_color":"#142235","background_color":"#101923","icons":[{"src":"/icon.svg","sizes":"any","type":"image/svg+xml","purpose":"any maskable"}]},media_type="application/manifest+json")

@app.get("/icon.svg")
def icon():
    return Response((Path(__file__).parent / "icon.svg").read_text(encoding="utf-8"),media_type="image/svg+xml")

@app.get("/sw.js")
def serviceworker():
    return Response("self.addEventListener('install',e=>self.skipWaiting());self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));",media_type="application/javascript")

@app.post("/api/auth/passkey/register/options")
def register_passkey_options(body: PasskeyBootstrap, origin=Depends(verify_origin)):
    return passkeys.register_options(body.code)

@app.post("/api/auth/passkey/register/finish")
def register_passkey_finish(body: PasskeyCredential, response: Response, origin=Depends(verify_origin)):
    passkeys.register_finish(body.code,body.credential)
    response.set_cookie("go_session",new_session("owner"),max_age=8*3600,
                        secure=True,httponly=True,samesite="strict",path="/")
    return {"ok":True}

@app.post("/api/auth/passkey/login/options")
def passkey_login_options(origin=Depends(verify_origin)):
    return passkeys.authentication_options()

@app.post("/api/auth/passkey/login/finish")
def passkey_login_finish(body: PasskeyLogin,response: Response,origin=Depends(verify_origin)):
    passkeys.authentication_finish(body.credential)
    response.set_cookie("go_session",new_session("owner"),max_age=8*3600,
                        secure=True,httponly=True,samesite="strict",path="/")
    return {"ok":True}

@app.post("/api/logout")
def logout(response: Response, origin=Depends(verify_origin)):
    response.delete_cookie("go_session", path="/", secure=True, httponly=True, samesite="strict")
    return {"ok":True}

@app.get("/api/session")
def session(authorized=Depends(require_operator)):
    return {"ok":True}

def _record_chat(message: str, result: dict) -> dict:
    """Conversation history is not the official works ledger."""
    try:
        db.save_chat_turn(message, result["reply"], result["phase"],
                          result.get("proposal_id") if result["phase"] == "pending" else None,
                          result.get("proposal_id") if result["phase"] == "flexible_pending" else None)
        result["history_saved"] = True
    except Exception:
        # Do not log message, response, SQL, DSN or credential details.
        logger.warning("GO_CHAT_HISTORY_PERSISTENCE=failed")
        result["history_saved"] = False
    return result


@app.get("/api/chat/history")
def chat_history(authorized=Depends(require_operator)):
    try:
        return {"turns": db.read_chat_turns()}
    except Exception:
        return JSONResponse(status_code=503, content={
            "phase": "database_unavailable", "turns": [],
        })


@app.post("/api/chat")
def chat(body: ChatMessage, authorized=Depends(require_operator), origin=Depends(verify_origin)):
    try:
        request_decision = flexible.decision_from_message(body.message)
        if request_decision is None:
            request_decision = flexible.decision_from_context(body.message)
        if request_decision:
            return flexible.decide(*request_decision)
    except Exception:
        logger.warning("GO_FLEXIBLE_DECISION=failed")
        return {"phase": "database_unavailable", "reply": "No pude confirmar en PostgreSQL; verificá antes de reintentar."}
    # En modo IA, todas las novedades y consultas pasan por el motor genérico.
    # El reconocedor anterior sólo queda como alternativa local sin Router.
    if os.getenv("GO_ROUTER_ENABLED") != "1":
        budget = work_query(body.message)
        if budget:
            try:
                with db.connection() as conn:
                    reply = answer_work_query(conn, budget)
                return _record_chat(body.message, {"reply": reply, "phase": "query"})
            except Exception:
                return _record_chat(body.message, {
                    "reply": "No pude consultar PostgreSQL. No voy a inventar un historial.",
                    "phase": "database_unavailable",
                })
        candidate = detect_work_registration(body.message) or detect_note(body.message)
        if candidate:
            try:
                ref = db.propose(candidate)
            except Exception:
                return _record_chat(body.message, {
                    "reply": "No pude guardar la propuesta. No hay cambios en los registros.",
                    "phase": "database_unavailable",
                })
            if candidate["tipo"] == "alta_obra":
                reply = (f"Propongo dar de alta la obra {candidate['presupuesto']} "
                         f"en {candidate['descripcion']}. Confirmá o descartá. "
                         "La obra todavía no fue registrada.")
            else:
                reply = (f"Propongo registrar para obra {candidate['presupuesto']}: "
                         f"{candidate['tipo']} ({candidate['estado']}, {candidate['fecha']}). "
                         f"Identificador: {ref}. Todavía no hay cambios.")
            return _record_chat(body.message, {
                "reply": reply, "phase": "pending", "proposal_id": ref,
            })
    # El navegador puede perder estado o enviar history arbitrario. El contexto
    # de diálogo sale sólo de PostgreSQL; nunca se considera registro oficial.
    try:
        history = db.read_router_context()
    except Exception:
        logger.warning("GO_ROUTER_CONTEXT_READ=failed")
        history = []
    try:
        result = flexible.interpret(body.message, history)
        return _record_chat(body.message, result)
    except flexible.InvalidProposal:
        return _record_chat(body.message, {
            "reply": "Necesito aclarar la categoría, los datos o la obra antes de proponer cambios. No se modificaron registros.",
            "phase": "needs_clarification",
        })
    except router.RouterUnavailable as exc:
        reason = str(exc)
        safe_reason = reason if reason in (
            "router_pending_validation", "router_not_configured",
            "router_http_401", "router_http_403", "router_http_400",
            "router_http_422", "router_invalid_response", "router_unavailable",
        ) else "router_unavailable"
        logger.warning("GO_ROUTER_FAILURE reason=%s", safe_reason)
        if reason == "router_pending_validation":
            reply = "El chat inteligente sigue deshabilitado hasta validar los modelos gratuitos del Router. No se modificaron datos."
            phase = "router_disabled"
        elif reason in ("router_http_401", "router_http_403"):
            reply = "El Router rechazó la autenticación de G.O. No se modificaron datos."
            phase = "router_unavailable"
        elif reason in ("router_http_400", "router_http_422"):
            reply = "El Router rechazó el formato de la solicitud de G.O. No se modificaron datos."
            phase = "router_unavailable"
        else:
            reply = "El Router no está disponible. No se modificaron datos."
            phase = "router_unavailable"
        return _record_chat(body.message, {"reply": reply, "phase": phase})
    except Exception:
        logger.warning("GO_FLEXIBLE_INTERPRETATION=failed")
        return _record_chat(body.message, {
            "reply": "No pude consultar PostgreSQL o interpretar la respuesta. No se modificaron registros.",
            "phase": "database_unavailable",
        })


@app.post("/api/proposals/decision")
def decision(body: Decision, authorized=Depends(require_operator), origin=Depends(verify_origin)):
    try:
        return {"reply":db.decide(body.proposal_id,body.confirm)}
    except ValueError:
        return {"reply":"Identificador inválido."}
    except Exception:
        return {"reply":"Falló PostgreSQL; verificá el estado antes de reintentar.","phase":"database_unavailable"}

@app.post("/api/attachments")
async def upload_attachment(
    request: Request,
    filename: str | None = Header(default=None, alias="X-GO-Filename"),
    authorized=Depends(require_operator),
    origin=Depends(verify_origin),
):
    """Solo sesión WebAuthn y origen HTTPS; streaming acotado sin multipart."""
    size = 0
    chunks = []
    # La petición se lee una única vez y nunca se escribe en el directorio web.
    async for chunk in request.stream():
        size += len(chunk)
        if size > attachments.MAX_BYTES:
            raise HTTPException(413, "El adjunto supera el máximo de 5 MB")
        chunks.append(chunk)
    try:
        item = attachments.stage(b"".join(chunks), filename)
    except attachments.InvalidAttachment as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception:
        return JSONResponse(status_code=503, content={
            "phase": "database_unavailable",
            "reply": "No pude recibir el archivo en PostgreSQL. No quedó confirmado.",
        })
    analysis = item.get("analisis", {})
    doc_type = analysis.get("tipo", "sin_clasificar")
    fields = analysis.get("campos", {})
    budget = fields.get("presupuesto", {}).get("valor")
    suggestion = f" Se detectó presupuesto {budget} (sin verificar asociación)." if budget else ""
    return {
        "phase": "attachment_pending", "attachment_id": item["id"],
        "analisis": analysis,
        "reply": f"Recibí {item['nombre']} como {item['formato']}. "
                 f"Clasificación preliminar: {doc_type}.{suggestion} "
                 "Original y extracción pendientes de confirmación; no se vinculó ninguna obra.",
    }


@app.post("/api/attachments/decision")
def attachment_decision(
    body: AttachmentDecision,
    authorized=Depends(require_operator),
    origin=Depends(verify_origin),
):
    try:
        return attachments.decide(body.attachment_id, body.confirm, body.presupuesto)
    except attachments.InvalidAttachment as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception:
        return JSONResponse(status_code=503, content={
            "phase": "database_unavailable",
            "reply": "PostgreSQL no respondió; verificá antes de reintentar.",
        })
