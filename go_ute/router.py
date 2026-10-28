"""Cliente estricto de Router para Gestión de Obras UTE."""
import os
import httpx

class RouterUnavailable(Exception):
    pass

def answer(messages: list[dict]) -> str:
    if os.getenv("GO_ROUTER_ENABLED") != "1":
        raise RouterUnavailable("router_pending_validation")
    url=os.getenv("GO_ROUTER_URL","http://127.0.0.1:8010").rstrip("/")
    token=os.getenv("GO_ROUTER_TOKEN","")
    if not token or not url.startswith(("http://127.0.0.1:","http://localhost:","https://")):
        raise RouterUnavailable("router_not_configured")
    try:
        response=httpx.post(url+"/route",headers={"Authorization":"Bearer "+token},json={
            "task":messages[-1]["content"],
            "conversation":messages[:-1][-12:],
            "context":"Sos G.O., asistente de gestión de obras UTE. Respondé en español argentino. Nunca afirmes guardar datos si no están confirmados en PostgreSQL. Distinguí previsto de realizado. No inventes números de presupuesto, permisos ni fechas.",
            "required_capabilities":["chat"],"application_name":"go-ute"
        },timeout=45)
        if response.status_code != 200:
            raise RouterUnavailable("router_http_"+str(response.status_code))
        result=response.json()
        if not result.get("ok") or not isinstance(result.get("text"),str) or not result["text"].strip():
            raise RouterUnavailable("router_invalid_response")
        return result["text"].strip()
    except (httpx.RequestError,ValueError) as exc:
        raise RouterUnavailable("router_unavailable") from exc
