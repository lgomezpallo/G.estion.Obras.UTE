"""El código inicial nunca debe emitirse en CI ni en un proceso no interactivo."""
from scripts import bootstrap_passkey

def test_bootstrap_refuses_ci(monkeypatch, capsys):
    monkeypatch.setenv("CI", "true")
    assert bootstrap_passkey.main() == 2
    captured = capsys.readouterr()
    assert "terminal privada" in captured.err
    assert "Código de activación" not in captured.out

def test_bootstrap_refuses_no_tty(monkeypatch, capsys):
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(bootstrap_passkey.sys.stdin, "isatty", lambda: False)
    assert bootstrap_passkey.main() == 2
    assert not capsys.readouterr().out
