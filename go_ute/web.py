"""PWA mínima de G.O.; interfaz sin dependencia de IAchat."""
HTML = """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"><meta name="theme-color" content="#142235"><link rel="manifest" href="/manifest.webmanifest"><title>Gestión de Obras UTE</title><style>
*{box-sizing:border-box}body{margin:0;background:#101923;color:#edf3fa;font:16px system-ui}.app{max-width:800px;margin:auto;height:100dvh;display:flex;flex-direction:column}header{padding:16px;border-bottom:1px solid #38465a;font-weight:700}main{flex:1;overflow:auto;padding:16px}.bubble{margin:12px 0;padding:12px;border-radius:12px;white-space:pre-wrap;background:#26354b}.mine{background:#29486e;margin-left:20%}form{display:flex;gap:8px;padding:12px;border-top:1px solid #38465a}textarea{flex:1;resize:vertical;min-height:48px;border:1px solid #4b5b70;border-radius:12px;background:#202d3e;color:white;padding:12px}button{background:#78a9fa;border:0;border-radius:12px;padding:12px 18px;font-weight:700}small{display:block;color:#a9b5c7;padding:0 16px 9px}
</style></head><body><div class="app"><header>Gestión de Obras UTE</header><main id="messages" aria-live="polite"><div class="bubble">Chat de prueba. Todavía no se registran movimientos definitivos.</div></main><form id="send"><textarea id="message" required placeholder="Contame una novedad o consultá una obra"></textarea><button>Enviar</button></form><small id="status">Verificando servicio…</small></div><script>
if("serviceWorker" in navigator){navigator.serviceWorker.register("/sw.js").catch(()=>{})}
const messages=document.getElementById("messages"),status=document.getElementById("status");
document.getElementById("send").addEventListener("submit",async e=>{
e.preventDefault();const box=document.getElementById("message"),value=box.value.trim();if(!value)return;
const node=document.createElement("div");node.className="bubble mine";node.textContent=value;messages.appendChild(node);box.value="";
try{const r=await fetch("/api/chat",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({message:value})});const d=await r.json();const reply=document.createElement("div");reply.className="bubble";reply.textContent=d.reply||"Sin respuesta";messages.appendChild(reply);status.textContent=r.ok?"Respuesta recibida":"Servicio no disponible";}catch(err){status.textContent="Error de conexión";}messages.scrollTop=messages.scrollHeight;
});
fetch("/health").then(r=>{status.textContent=r.ok?"Servicio disponible":"Servicio no disponible"}).catch(()=>{status.textContent="Sin conexión"});
</script></body></html>"""
