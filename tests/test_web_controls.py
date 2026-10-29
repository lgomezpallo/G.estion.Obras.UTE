from go_ute.web import HTML
def test_controles_para_confirmacion():
    assert 'Confirmar' in HTML
    assert 'Descartar' in HTML
    assert '/api/proposals/decision' in HTML
def test_login_google():
    assert '/api/auth/passkey/login/options' in HTML
    assert '/api/auth/passkey/register/options' in HTML
    assert 'navigator.credentials.get' in HTML
    assert 'same-origin' in HTML
    assert 'go.tempkey' not in HTML
def test_historial_conversacional():
    assert 'history' in HTML
    assert 'role:"assistant"' in HTML


def test_router_errors_not_saved_as_conversation_history():
    assert '["router_disabled","router_unavailable","database_unavailable"].includes(d.phase)' in HTML
    assert 'Chat inteligente pendiente de habilitación' in HTML


def test_chat_prevents_concurrent_submits_and_restores_button():
    # Un envío lento no puede disparar un segundo POST ni duplicar propuestas.
    assert 'if(sending)return;' in HTML
    assert 'sending=true;sendButton.disabled=true;' in HTML
    assert 'finally{sending=false;sendButton.disabled=false;' in HTML
    assert '<button type="submit">Enviar</button>' in HTML


def test_welcome_explains_confirm_before_persisting():
    assert 'Los movimientos se guardan únicamente después de tu confirmación.' in HTML
    assert 'Todavía no se registran movimientos definitivos.' not in HTML



def test_postgresql_failure_keeps_proposal_confirmation_retryable():
    assert 'd.phase==="database_unavailable"||flexible&&!(["decision_confirmed","decision_discarded","resolved"].includes(d.phase))' in HTML
    assert 'actions.querySelectorAll("button").forEach(x=>x.disabled=false);' in HTML


def test_failed_chat_submission_restores_message_without_duplicate_bubble():
    # Ante un HTTP fallido o corte de red, el texto debe seguir editable.
    assert 'const outgoing=bubble(value,"user");box.value="";' in HTML
    assert HTML.count('outgoing.remove();box.value=value;') == 2
    assert 'finally{sending=false;sendButton.disabled=false;' in HTML


def test_async_health_does_not_overwrite_login_or_chat_status():
    # /api/session es la fuente del estado de login; no lanzar otro fetch
    # que pueda completar después de un error de chat y ocultarlo.
    assert 'fetch("/api/session"' in HTML
    assert 'fetch("/health").then' not in HTML


def test_resolved_proposals_are_not_actionable_after_new_session():
    assert 'const resolvedProposals=new Set(' in HTML
    assert '["decision_confirmed","decision_discarded"].includes(t.phase)' in HTML
    assert 't.phase==="pending"&&t.proposal_id&&!resolvedProposals.has(t.proposal_id)' in HTML

def test_flexible_pending_actions_use_chat_confirmation_and_survive_reload():
    assert 't.phase==="flexible_pending"&&t.flexible_proposal_id' in HTML
    assert 'pendingActions(t.flexible_proposal_id,true)' in HTML
    assert 'pendingActions(d.proposal_id,true)' in HTML
    assert 'flexible?"/api/chat":"/api/proposals/decision"' in HTML
    assert '(confirm?"Confirmo":"Descarto")+" propuesta "+id' in HTML
    assert 't.proposal_id||t.flexible_proposal_id' in HTML
