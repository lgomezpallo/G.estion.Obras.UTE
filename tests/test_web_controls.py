from go_ute.web import HTML
def test_controles_para_confirmacion():
    assert 'Confirmar' in HTML
    assert 'Descartar' in HTML
    assert '/api/proposals/decision' in HTML
def test_clave_en_headers():
    assert 'Authorization' in HTML
    assert 'sessionStorage' in HTML
def test_historial_conversacional():
    assert 'history' in HTML
    assert 'role:"assistant"' in HTML
