from go_ute.web import HTML
def test_controles_para_confirmacion():
    assert 'Confirmar' in HTML
    assert 'Descartar' in HTML
    assert '/api/proposals/decision' in HTML
def test_login_google():
    assert '/api/auth/google' in HTML
    assert 'accounts.google.com/gsi/client' in HTML
    assert 'same-origin' in HTML
    assert 'go.tempkey' not in HTML
def test_historial_conversacional():
    assert 'history' in HTML
    assert 'role:"assistant"' in HTML
