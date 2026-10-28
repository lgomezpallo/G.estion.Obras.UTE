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
