"""PWA mínima de G.O.; interfaz sin dependencia de IAchat."""
HTML = """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"><meta name="theme-color" content="#142235"><link rel="manifest" href="/manifest.webmanifest"><title>Gestión de Obras UTE</title><style>
*{box-sizing:border-box}body{margin:0;background:#101923;color:#edf3fa;font:16px system-ui}.app{max-width:800px;margin:auto;height:100dvh;display:flex;flex-direction:column}header{padding:16px;border-bottom:1px solid #38465a;font-weight:700}main{flex:1;overflow:auto;padding:16px}.bubble{margin:12px 0;padding:12px;border-radius:12px;white-space:pre-wrap;background:#26354b}.mine{background:#29486e;margin-left:20%}form{display:flex;gap:8px;padding:12px;border-top:1px solid #38465a}textarea{flex:1;resize:vertical;min-height:48px;border:1px solid #4b5b70;border-radius:12px;background:#202d3e;color:white;padding:12px}button{background:#78a9fa;border:0;border-radius:12px;padding:12px 18px;font-weight:700} .actions{display:flex;gap:8px;margin:8px 0}.actions button{flex:1}.secondary{background:#475569;color:white}.auth{padding:10px 14px;border-bottom:1px solid #38465a}.auth input{width:70%;padding:9px;background:#202d3e;border:1px solid #4b5b70;color:white;border-radius:8px}small{display:block;color:#a9b5c7;padding:0 16px 9px}
</style></head><body><div class="app"><header>Gestión de Obras UTE</header><div class="auth"><div id="googleSignIn"></div><small id="loginHint">Ingresá con una cuenta de Google autorizada.</small></div><main id="messages" aria-live="polite"><div class="bubble">Chat de prueba. Todavía no se registran movimientos definitivos.</div></main><form id="send"><textarea id="message" required placeholder="Contame una novedad o consultá una obra"></textarea><button>Enviar</button></form><small id="status">Verificando servicio…</small></div><script>
if("serviceWorker" in navigator){navigator.serviceWorker.register("/sw.js").catch(()=>{})}
const messages=document.getElementById("messages"),status=document.getElementById("status");
async function startGoogle(){
  try{
    const config=await (await fetch("/api/auth/google-config")).json();
    if(!config.client_id){status.textContent="Ingreso con Google pendiente de configurar";return;}
    const script=document.createElement("script");
    script.src="https://accounts.google.com/gsi/client";script.async=true;
    script.onload=()=>{
      google.accounts.id.initialize({client_id:config.client_id,callback:async ({credential})=>{
        const r=await fetch("/api/auth/google",{method:"POST",headers:{"Content-Type":"application/json"},credentials:"same-origin",body:JSON.stringify({credential})});
        if(r.ok){document.querySelector(".auth").hidden=true;status.textContent="Sesión iniciada con Google";}
        else{status.textContent="Esta cuenta no pudo ingresar a G.O.";}
      }});
      google.accounts.id.renderButton(document.getElementById("googleSignIn"),{theme:"outline",size:"large",text:"signin_with"});
    };
    document.head.appendChild(script);
  }catch(e){status.textContent="No fue posible cargar el acceso con Google";}
}
fetch("/api/session",{credentials:"same-origin"}).then(r=>{if(r.ok)document.querySelector(".auth").hidden=true;else startGoogle();}).catch(()=>startGoogle());
const history=[];
function bubble(text,who){const item=document.createElement("div");item.className="bubble"+(who==="user"?" mine":"");item.textContent=text;messages.appendChild(item);return item;}
async function decide(id,confirm,actions){actions.querySelectorAll("button").forEach(x=>x.disabled=true);try{
const r=await fetch("/api/proposals/decision",{method:"POST",headers:{"Content-Type":"application/json"},credentials:"same-origin",body:JSON.stringify({proposal_id:id,confirm})});
if(!r.ok)throw Error("HTTP "+r.status);const d=await r.json();bubble(d.reply||"Sin respuesta","assistant");
}catch(e){bubble("No pude completar la decisión: "+e.message,"assistant");actions.querySelectorAll("button").forEach(x=>x.disabled=false);}}

document.getElementById("send").addEventListener("submit",async e=>{
e.preventDefault();const box=document.getElementById("message"),value=box.value.trim();if(!value)return;
bubble(value,"user");box.value="";
try{const r=await fetch("/api/chat",{method:"POST",headers:{"Content-Type":"application/json"},credentials:"same-origin",body:JSON.stringify({message:value,history})});
if(!r.ok){status.textContent=r.status===401||r.status===503?"Iniciá sesión o revisá la configuración":"Error HTTP "+r.status;return;}
const d=await r.json();bubble(d.reply||"Sin respuesta","assistant");
history.push({role:"user",content:value},{role:"assistant",content:d.reply||""});if(history.length>24)history.splice(0,history.length-24);
if(d.phase==="pending"&&d.proposal_id){const actions=document.createElement("div");actions.className="actions";const yes=document.createElement("button");yes.textContent="Confirmar";yes.onclick=()=>decide(d.proposal_id,true,actions);const no=document.createElement("button");no.textContent="Descartar";no.className="secondary";no.onclick=()=>decide(d.proposal_id,false,actions);actions.append(yes,no);messages.appendChild(actions);}
status.textContent="Respuesta recibida";
}catch(err){status.textContent="Error de conexión";}messages.scrollTop=messages.scrollHeight;
});
fetch("/health").then(r=>{status.textContent=r.ok?"Servicio disponible":"Servicio no disponible"}).catch(()=>{status.textContent="Sin conexión"});
</script></body></html>"""
