from datetime import date
from go_ute.workflow import detect_note, detect_work_registration
from go_ute.queries import work_query

def test_trabajo_previsto_no_se_confunde_con_realizado():
    result = detect_note("Mañana excavarán en la obra 1184", today=date(2026,10,26))
    assert result["estado"] == "previsto"
    assert result["fecha"] == "2026-10-27"

def test_ambiguo_no_se_registra():
    assert detect_note("Creo que excavaron en la obra 1184 hoy", today=date(2026,10,26)) is None

def test_dos_obras_no_se_mezclan():
    assert detect_note("Hoy excavaron en obra 1184 y obra 1181", today=date(2026,10,26)) is None

def test_consulta_explicita():
    assert work_query("¿Qué hicieron en la obra 1184?") == "1184"

def test_novedad_no_es_consulta():
    assert work_query("Hoy excavaron en la obra 1184") is None


def test_explicit_work_registration_is_only_a_proposal():
    result = detect_work_registration("Registrá la obra 1190 en Alsina 354", today=date(2026, 10, 28))
    assert result == {
        "presupuesto": "1190", "tipo": "alta_obra", "estado": "pendiente",
        "fecha": "2026-10-28", "descripcion": "Alsina 354",
    }


def test_work_registration_rejects_ambiguity_and_noncommands():
    assert detect_work_registration("Creo que hay que registrar obra 1190 en Alsina 354") is None
    assert detect_work_registration("Obra 1190 en Alsina 354") is None
    assert detect_work_registration("Registrá obra 1190 en Alsina 354 y obra 1184") is None
    assert detect_work_registration("Registrá obra 1190 en 1234") is None


def test_confirm_work_registration_never_creates_a_movement(monkeypatch):
    from contextlib import contextmanager
    from go_ute import db

    statements = []
    class Result:
        def __init__(self, row):
            self.row = row
        def fetchone(self):
            return self.row
    class FakeConnection:
        def execute(self, sql, params=()):
            statements.append((sql, params))
            if "FROM propuestas WHERE" in sql:
                return Result(("1190", "alta_obra", "pendiente", date(2026,10,28),
                               "Alsina 354", "pendiente"))
            if "INSERT INTO obras" in sql:
                return Result(("synthetic-work-id",))
            return Result(None)
    @contextmanager
    def fake_connection():
        yield FakeConnection()

    monkeypatch.setattr(db, "connection", fake_connection)
    reply = db.decide("00000000-0000-4000-8000-000000000001", True)
    assert "Obra 1190 registrada en Alsina 354" in reply
    assert any("INSERT INTO obras" in sql for sql, _ in statements)
    assert any("situacion='confirmada'" in sql for sql, _ in statements)
    assert not any("INSERT INTO movimientos" in sql for sql, _ in statements)


def test_confirm_duplicate_work_does_not_insert_another(monkeypatch):
    from contextlib import contextmanager
    from go_ute import db

    statements = []
    class Result:
        def __init__(self, row):
            self.row = row
        def fetchone(self):
            return self.row
    class FakeConnection:
        def execute(self, sql, params=()):
            statements.append(sql)
            if "FROM propuestas WHERE" in sql:
                return Result(("1190", "alta_obra", "pendiente", date(2026,10,28),
                               "Alsina 354", "pendiente"))
            return Result(None)
    @contextmanager
    def fake_connection():
        yield FakeConnection()

    monkeypatch.setattr(db, "connection", fake_connection)
    reply = db.decide("00000000-0000-4000-8000-000000000001", True)
    assert "ya estaba registrada" in reply
    assert any("ON CONFLICT (presupuesto) DO NOTHING" in sql for sql in statements)
    assert any("situacion='descartada'" in sql for sql in statements)
    assert not any("INSERT INTO movimientos" in sql for sql in statements)


def test_confirmation_and_discard_audit_are_atomic_and_not_duplicated(monkeypatch):
    from contextlib import contextmanager
    from go_ute import db

    for confirm in (True, False):
        statements = []
        state = {"situation": "pendiente"}
        class Result:
            def __init__(self, row=None):
                self.row = row
            def fetchone(self):
                return self.row
        class FakeConnection:
            def execute(self, sql, params=()):
                statements.append((sql, params))
                if "FROM propuestas WHERE" in sql:
                    return Result(("1190", "excavacion", "realizado",
                                   date(2026, 10, 29), "Hoy excavaron en la obra 1190",
                                   state["situation"]))
                if "SELECT id FROM obras" in sql:
                    return Result(("work-id",))
                if "UPDATE propuestas SET situacion=" in sql:
                    state["situation"] = "confirmada" if confirm else "descartada"
                return Result()
        @contextmanager
        def fake_connection():
            yield FakeConnection()

        monkeypatch.setattr(db, "connection", fake_connection)
        ref = "00000000-0000-4000-8000-000000000001"
        reply = db.decide(ref, confirm)
        audit = [(sql, params) for sql, params in statements
                 if "INSERT INTO go_chat_turns" in sql]
        assert len(audit) == 1
        assert audit[0][1][0] == ("Confirmar propuesta" if confirm else "Descartar propuesta")
        assert audit[0][1][1] == reply
        assert audit[0][1][2] == ("decision_confirmed" if confirm else "decision_discarded")
        assert audit[0][1][3] == ref
        assert "ya fue resuelta" in db.decide(ref, confirm)
        assert len([sql for sql, _ in statements if "INSERT INTO go_chat_turns" in sql]) == 1
        assert len([sql for sql, _ in statements if "INSERT INTO movimientos" in sql]) == (1 if confirm else 0)


def test_missing_work_does_not_record_false_confirmation(monkeypatch):
    from contextlib import contextmanager
    from go_ute import db

    statements = []
    class Result:
        def __init__(self, row=None):
            self.row = row
        def fetchone(self):
            return self.row
    class FakeConnection:
        def execute(self, sql, params=()):
            statements.append(sql)
            if "FROM propuestas WHERE" in sql:
                return Result(("1190", "excavacion", "realizado",
                               date(2026, 10, 29), "Excavaron", "pendiente"))
            if "SELECT id FROM obras" in sql:
                return Result(None)
            return Result()
    @contextmanager
    def fake_connection():
        yield FakeConnection()

    monkeypatch.setattr(db, "connection", fake_connection)
    assert "no existe" in db.decide("00000000-0000-4000-8000-000000000001", True)
    assert not any("INSERT INTO go_chat_turns" in sql for sql in statements)
    assert not any("INSERT INTO movimientos" in sql for sql in statements)
