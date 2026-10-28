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
