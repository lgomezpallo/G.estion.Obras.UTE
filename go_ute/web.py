"""PWA mínima de G.O.; interfaz sin dependencia de IAchat."""
HTML = """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"><meta name="theme-color" content="#142235"><link rel="manifest" href="/manifest.webmanifest"><title>Gestión de Obras UTE</title><style>
*{box-sizing:border-box}body{margin:0;background:#101923;color:#edf3fa;font:16px system-ui}.app{max-width:800px;margin:auto;height:100dvh;display:flex;flex-direction:column}header{padding:16px;border-bottom:1px solid #38465a;font-weight:700}main{flex:1;overflow:auto;padding:16px}.bubble{margin:12px 0;padding:12px;border-radius:12px;white-space:pre-wrap;background:#26354b}.mine{background:#29486e;margin-left:20%}form{display:flex;gap:8px;padding:12px;border-top:1px solid #38465a}textarea{flex:1;resize:vertical;min-height:48px;border:1px solid #4b5b70;border-radius:12px;background:#202d3e;color:white;padding:12px}button{background:#78a9fa;border:0;border-radius:12px;padding:12px 18px;font-weight:700} .actions{display:flex;gap:8px;margin:8px 0}.actions button{flex:1}.secondary{background:#475569;color:white}.auth{padding:10px 14px;border-bottom:1px solid #38465a}.auth input{width:70%;padding:9px;background:#202d3e;border:1px solid #4b5b70;color:white;border-radius:8px}small{display:block;color:#a9b5c7;padding:0 16px 9px}
</style></head><body><div class="app"><header>Gestión de Obras UTE</header><div class="auth"><button type="button" id="passkeyLogin">Ingresar con huella</button><div id="passkeySetup" hidden><input type="text" id="activationCode" autocomplete="off" placeholder="Código de activación inicial"><button type="button" id="passkeyRegister">Registrar este teléfono</button></div><button type="button" class="secondary" id="setupToggle">Primer ingreso</button><small id="loginHint">Android puede pedir huella, PIN o patrón.</small></div><main id="messages" aria-live="polite"><div class="bubble">Consultá obras o proponé novedades. Los movimientos se guardan únicamente después de tu confirmación.</div></main><form id="send"><textarea id="message" required placeholder="Contame una novedad o consultá una obra"></textarea><button type="submit">Enviar</button></form><div class="actions" style="padding:0 12px"><input type="file" id="attachmentFile" accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg" aria-label="Elegir adjunto" style="min-width:0;max-width:65%"><button type="button" id="uploadAttachment">Adjuntar</button></div><small id="status">Verificando servicio…</small></div><script>
if("serviceWorker" in navigator){navigator.serviceWorker.register("/sw.js").catch(()=>{})}
const messages=document.getElementById("messages"),status=document.getElementById("status");
function decode64(v){const s=atob(v.replace(/-/g,"+").replace(/_/g,"/")+"=".repeat((4-v.length%4)%4));return Uint8Array.from(s,c=>c.charCodeAt(0));}
function encode64(buffer){return btoa(String.fromCharCode(...new Uint8Array(buffer))).replaceAll("+","-").replaceAll("/","_").replace(/=+$/,"");}
function prepareOptions(x){x.challenge=decode64(x.challenge);if(x.user)x.user.id=decode64(x.user.id);if(x.excludeCredentials)x.excludeCredentials=x.excludeCredentials.map(c=>({...c,id:decode64(c.id)}));if(x.allowCredentials)x.allowCredentials=x.allowCredentials.map(c=>({...c,id:decode64(c.id)}));return x;}
function credentialJSON(c){const r=c.response;const x={id:c.id,rawId:encode64(c.rawId),type:c.type,response:{clientDataJSON:encode64(r.clientDataJSON)}};if(r.attestationObject)x.response.attestationObject=encode64(r.attestationObject);if(r.authenticatorData)x.response.authenticatorData=encode64(r.authenticatorData);if(r.signature)x.response.signature=encode64(r.signature);if(r.userHandle)x.response.userHandle=encode64(r.userHandle);return x;}
async function postAuth(path,data){const r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},credentials:"same-origin",body:JSON.stringify(data)});if(!r.ok)throw Error("Solicitud rechazada ("+r.status+")");return r.json();}
function loggedIn(){document.querySelector(".auth").hidden=true;status.textContent="Acceso autorizado";loadHistory();}
document.getElementById("setupToggle").onclick=()=>{document.getElementById("passkeySetup").hidden=false;};
document.getElementById("passkeyRegister").onclick=async()=>{
 try{
  if(!window.PublicKeyCredential)throw Error("Este navegador no admite passkeys");
  const code=document.getElementById("activationCode").value.trim();
  const options=prepareOptions(await postAuth("/api/auth/passkey/register/options",{code}));
  const cred=await navigator.credentials.create({publicKey:options});
  await postAuth("/api/auth/passkey/register/finish",{code,credential:credentialJSON(cred)});
  document.getElementById("activationCode").value="";loggedIn();
 }catch(e){status.textContent="Registro no completado: "+e.message;}
};
document.getElementById("passkeyLogin").onclick=async()=>{
 try{
  if(!window.PublicKeyCredential)throw Error("Este navegador no admite passkeys");
  const options=prepareOptions(await postAuth("/api/auth/passkey/login/options",{}));
  const cred=await navigator.credentials.get({publicKey:options});
  await postAuth("/api/auth/passkey/login/finish",{credential:credentialJSON(cred)});
  loggedIn();
 }catch(e){status.textContent="Ingreso no completado: "+e.message;}
};
fetch("/api/session",{credentials:"same-origin"}).then(r=>{if(r.ok)loggedIn();else status.textContent="Ingresá con tu huella o registrá el teléfono";}).catch(()=>{status.textContent="Sin conexión"});
const history=[];
let historyLoaded=false;
function bubble(text,who){const item=document.createElement("div");item.className="bubble"+(who==="user"?" mine":"");item.textContent=text;messages.appendChild(item);return item;}
function pendingActions(id,flexible=false){
 const actions=document.createElement("div");actions.className="actions";
 const yes=document.createElement("button");yes.textContent="Confirmar";yes.onclick=()=>decide(id,true,actions,flexible);
 const no=document.createElement("button");no.textContent="Descartar";no.className="secondary";no.onclick=()=>decide(id,false,actions,flexible);
 actions.append(yes,no);messages.appendChild(actions);
}
async function loadHistory(){
 if(historyLoaded||sending)return;
 try{
  const r=await fetch("/api/chat/history",{credentials:"same-origin"});
  if(!r.ok)return;
  const d=await r.json();if(!Array.isArray(d.turns))return;
  historyLoaded=true;
  if(d.turns.length)messages.textContent="";
  // A resolved proposal must not show stale confirmation buttons on a new session.
  const resolvedProposals=new Set(d.turns.filter(t=>["decision_confirmed","decision_discarded"].includes(t.phase)&&(t.proposal_id||t.flexible_proposal_id)).map(t=>t.proposal_id||t.flexible_proposal_id));
  for(const t of d.turns){
   if(typeof t.message!=="string"||typeof t.reply!=="string")continue;
   bubble(t.message,"user");bubble(t.reply,"assistant");
   if(t.phase==="pending"&&t.proposal_id&&!resolvedProposals.has(t.proposal_id))pendingActions(t.proposal_id);
   if(t.phase==="flexible_pending"&&t.flexible_proposal_id&&!resolvedProposals.has(t.flexible_proposal_id))pendingActions(t.flexible_proposal_id,true);
   if(!["router_disabled","router_unavailable","database_unavailable"].includes(t.phase)){
    history.push({role:"user",content:t.message},{role:"assistant",content:t.reply});
   }
  }
  if(history.length>24)history.splice(0,history.length-24);
  messages.scrollTop=messages.scrollHeight;
 }catch(e){status.textContent="No pude recuperar el historial de PostgreSQL";}
}
async function decide(id,confirm,actions,flexible=false){actions.querySelectorAll("button").forEach(x=>x.disabled=true);try{
const r=await fetch(flexible?"/api/chat":"/api/proposals/decision",{method:"POST",headers:{"Content-Type":"application/json"},credentials:"same-origin",body:JSON.stringify(flexible?{message:(confirm?"Confirmo":"Descarto")+" propuesta "+id}:{proposal_id:id,confirm})});
if(!r.ok)throw Error("HTTP "+r.status);const d=await r.json();bubble(d.reply||"Sin respuesta","assistant");
if(d.phase==="database_unavailable"||flexible&&!(["decision_confirmed","decision_discarded","resolved"].includes(d.phase))){status.textContent="No se completó la decisión; podés revisar y reintentar";actions.querySelectorAll("button").forEach(x=>x.disabled=false);}
}catch(e){bubble("No pude completar la decisión: "+e.message,"assistant");actions.querySelectorAll("button").forEach(x=>x.disabled=false);}}

const sendForm=document.getElementById("send"),sendButton=sendForm.querySelector('button[type="submit"]');
let sending=false;
sendForm.addEventListener("submit",async e=>{
e.preventDefault();if(sending)return;
const box=document.getElementById("message"),value=box.value.trim();if(!value)return;
sending=true;sendButton.disabled=true;
const outgoing=bubble(value,"user");box.value="";
try{const r=await fetch("/api/chat",{method:"POST",headers:{"Content-Type":"application/json"},credentials:"same-origin",body:JSON.stringify({message:value,history})});
if(!r.ok){outgoing.remove();box.value=value;status.textContent=r.status===401||r.status===503?"Iniciá sesión o revisá la configuración":"Error HTTP "+r.status;return;}
const d=await r.json();bubble(d.reply||"Sin respuesta","assistant");
if(!["router_disabled","router_unavailable","database_unavailable"].includes(d.phase)){history.push({role:"user",content:value},{role:"assistant",content:d.reply||""});if(history.length>24)history.splice(0,history.length-24);}
if(d.phase==="pending"&&d.proposal_id)pendingActions(d.proposal_id);
if(d.phase==="flexible_pending"&&d.proposal_id)pendingActions(d.proposal_id,true);
status.textContent=d.phase==="router_disabled"?"Chat inteligente pendiente de habilitación":d.phase==="router_unavailable"?"Router no disponible":d.phase==="database_unavailable"?"PostgreSQL no disponible":d.history_saved===false?"Respuesta recibida; historial no guardado":"Respuesta recibida";
}catch(err){outgoing.remove();box.value=value;status.textContent="Error de conexión";}finally{sending=false;sendButton.disabled=false;messages.scrollTop=messages.scrollHeight;}
});
// El estado de sesión y los resultados del chat son la fuente del estado visible.
// No iniciar otro health asíncrono que pueda sobrescribir errores o "Acceso autorizado".

const attachmentInput=document.getElementById("attachmentFile"),uploadButton=document.getElementById("uploadAttachment");
uploadButton.onclick=async()=>{
 const file=attachmentInput.files[0];if(!file)return;
 if(file.size>5*1024*1024){status.textContent="El adjunto supera 5 MB";return;}
 uploadButton.disabled=true;
 try{
  const r=await fetch("/api/attachments",{method:"POST",credentials:"same-origin",headers:{"X-GO-Filename":encodeURIComponent(file.name)},body:file});
  const d=await r.json();
  if(!r.ok)throw Error(d.detail||d.reply||"HTTP "+r.status);
  bubble(d.reply,"assistant");attachmentInput.value="";
  if(d.phase==="attachment_pending"&&d.attachment_id){
   const actions=document.createElement("div");actions.className="actions";
   const suggested=d.analisis?.campos?.presupuesto?.valor;
   const yes=document.createElement("button");yes.textContent=suggested?"Guardar sin vincular":"Guardar adjunto";
   const no=document.createElement("button");no.className="secondary";no.textContent="Descartar";
   async function resolve(confirm,presupuesto=null){
    actions.querySelectorAll("button").forEach(b=>b.disabled=true);
    try{
     const res=await fetch("/api/attachments/decision",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json"},body:JSON.stringify({attachment_id:d.attachment_id,confirm,presupuesto})});
     const result=await res.json();
     if(!res.ok)throw Error(result.detail||result.reply||"HTTP "+res.status);
     bubble(result.reply,"assistant");
     if(result.phase==="attachment_saved"||result.phase==="attachment_discarded"||result.phase==="attachment_resolved"){actions.remove();}
     else{actions.querySelectorAll("button").forEach(b=>b.disabled=false);}
    }catch(e){status.textContent="No se resolvió el adjunto: "+e.message;actions.querySelectorAll("button").forEach(b=>b.disabled=false);}
   }
   yes.onclick=()=>resolve(true);no.onclick=()=>resolve(false);
   if(suggested){
    const link=document.createElement("button");link.textContent="Vincular a obra "+suggested;
    link.onclick=()=>resolve(true,suggested);actions.appendChild(link);
   }
   actions.append(yes,no);messages.appendChild(actions);
  }
  status.textContent="Adjunto recibido; falta confirmación";
 }catch(e){status.textContent="No pude recibir el adjunto: "+e.message;}
 finally{uploadButton.disabled=false;messages.scrollTop=messages.scrollHeight;}
};
</script></body></html>"""
