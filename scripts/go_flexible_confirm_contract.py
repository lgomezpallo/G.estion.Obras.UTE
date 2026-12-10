"""Real PostgreSQL contract for the EXISTING G.O. flexible approval engine.

Runs after go_http_postgres_e2e.py against its disposable PostgreSQL 16 fixture.
Never calls Router, never uses Oracle, never imports work spreadsheets, and
never runs against a non-local/non-contract database.
"""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlparse

import psycopg

from go_ute import flexible
from iachat.go_work_context import official_context


def _contract_dsn() -> str:
    dsn = os.environ["GO_CONTRACT_ADMIN_DSN"]
    url = urlparse(dsn)
    if (
        url.scheme not in ("postgresql", "postgres")
        or url.hostname != "127.0.0.1"
        or url.port != 5432
        or url.path != "/go_contract"
        or os.environ.get("GO_CONTRACT_MIGRATIONS") != "migrations"
    ):
        raise RuntimeError("disposable_postgres_contract_required")
    return dsn


def _count(conn, table: str) -> int:
    # Names are fixed in code; no model/user input can reach SQL identifiers.
    if table not in {"go_record_events", "go_record_types", "go_record_proposals"}:
        raise ValueError("unexpected_contract_table")
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def main() -> None:
    os.environ["GO_DATABASE_URL"] = _contract_dsn()
    with psycopg.connect(os.environ["GO_DATABASE_URL"]) as conn:
        before_events = _count(conn, "go_record_events")
        # HTTP E2E confirms a measurement and then a new JSONB category
        # record plus its immutable correction. The disposable fixture thus
        # contains the original two events and three approved HTTP events.
        assert before_events == 5, "HTTP chat must confirm measurement and metadata lifecycle"
        # The additive migration must be safely re-runnable after a backup,
        # preserving every existing proposal and event in the disposable DB.
        before_proposals = _count(conn, "go_record_proposals")
        conn.execute(Path("migrations/007_flexible_actor_scope.sql").read_text(encoding="utf-8"))
        assert _count(conn, "go_record_events") == before_events
        assert _count(conn, "go_record_proposals") == before_proposals
        assert conn.execute(
            "SELECT COUNT(*) FROM information_schema.columns "
            "WHERE table_name='go_record_proposals' "
            "AND column_name IN ('creado_por','origen_conversacion','decidido_por')"
        ).fetchone()[0] == 3

    # An interpreted candidate is data only: staging never writes official events.
    pending = flexible.stage(
        {"intent": "record", "record_type": "medicion",
         "budget": "1093", "values": {"horas": 10}},
        "Registrá 10 horas para la obra 1093",
    )
    assert pending["phase"] == "flexible_pending"
    proposal = pending["proposal_id"]
    assert flexible.decision_from_message("Confirmo propuesta " + proposal) == (proposal, True)
    with psycopg.connect(os.environ["GO_DATABASE_URL"]) as conn:
        assert _count(conn, "go_record_events") == before_events
        assert conn.execute(
            "SELECT situacion FROM go_record_proposals WHERE id=%s", (proposal,)
        ).fetchone() == ("pendiente",)

    assert flexible.decide(proposal, True)["phase"] == "decision_confirmed"
    assert flexible.decide(proposal, True)["phase"] == "resolved"
    with psycopg.connect(os.environ["GO_DATABASE_URL"]) as conn:
        original = conn.execute(
            "SELECT id,version,datos FROM go_record_events WHERE propuesta_id=%s",
            (proposal,),
        ).fetchone()
        assert original and original[1] == 2 and original[2] == {"horas": 10}
        original_id = original[0]
        assert _count(conn, "go_record_events") == before_events + 1

    # Corrections append an immutable event; they never overwrite the old one.
    correction = flexible.stage(
        {"intent": "correct", "record_type": "medicion",
         "budget": "1093", "replaces": str(original_id),
         "values": {"horas": 12}},
        "Corregí a 12 horas la medición de la obra 1093",
    )
    assert correction["phase"] == "flexible_pending"
    with psycopg.connect(os.environ["GO_DATABASE_URL"]) as conn:
        assert _count(conn, "go_record_events") == before_events + 1
    assert flexible.decide(correction["proposal_id"], True)["phase"] == "decision_confirmed"
    with psycopg.connect(os.environ["GO_DATABASE_URL"]) as conn:
        current = conn.execute(
            "SELECT datos,reemplaza FROM go_record_events WHERE propuesta_id=%s",
            (correction["proposal_id"],),
        ).fetchone()
        assert current == ({"horas": 12}, original_id)
        assert conn.execute(
            "SELECT datos FROM go_record_events WHERE id=%s", (original_id,)
        ).fetchone() == ({"horas": 10},)

    discarded = flexible.stage(
        {"intent": "record", "record_type": "medicion",
         "budget": "1093", "values": {"horas": 99}},
        "Registrá 99 horas para obra 1093",
    )
    assert flexible.decide(discarded["proposal_id"], False)["phase"] == "decision_discarded"
    with psycopg.connect(os.environ["GO_DATABASE_URL"]) as conn:
        assert _count(conn, "go_record_events") == before_events + 2
        assert conn.execute(
            "SELECT situacion FROM go_record_proposals WHERE id=%s",
            (discarded["proposal_id"],),
        ).fetchone() == ("descartada",)

    # Real DB-level isolation: the proposal belongs to one authenticated
    # labor user AND one server-owned conversation, not merely a UUID.
    actor, convo = "g_ci_operator_a", "ci-work-conversation-a"
    scoped = flexible.stage(
        {"intent": "record", "record_type": "medicion",
         "budget": "1093", "values": {"horas": 17}},
        "Registrá 17 horas en obra 1093",
        actor=actor, conversation_id=convo,
    )
    scoped_id = scoped["proposal_id"]
    with psycopg.connect(os.environ["GO_DATABASE_URL"]) as conn:
        assert conn.execute(
            "SELECT creado_por,origen_conversacion,decidido_por,situacion "
            "FROM go_record_proposals WHERE id=%s", (scoped_id,),
        ).fetchone() == (actor, convo, None, "pendiente")
    count_before_scope = None
    with psycopg.connect(os.environ["GO_DATABASE_URL"]) as conn:
        count_before_scope = _count(conn, "go_record_events")
        legacy_turns_before = conn.execute(
            "SELECT COUNT(*) FROM go_chat_turns"
        ).fetchone()[0]
    assert flexible.decide(scoped_id, True)["phase"] == "unauthorized"
    assert flexible.decide(scoped_id, True, actor="g_ci_operator_b",
                           conversation_id=convo)["phase"] == "unauthorized"
    assert flexible.decide(scoped_id, True, actor=actor,
                           conversation_id="ci-other-conversation")["phase"] == "unauthorized"
    with psycopg.connect(os.environ["GO_DATABASE_URL"]) as conn:
        assert _count(conn, "go_record_events") == count_before_scope
        assert conn.execute(
            "SELECT situacion,decidido_por FROM go_record_proposals WHERE id=%s",
            (scoped_id,),
        ).fetchone() == ("pendiente", None)
    assert flexible.decide(scoped_id, True, actor=actor,
                           conversation_id=convo)["phase"] == "decision_confirmed"
    with psycopg.connect(os.environ["GO_DATABASE_URL"]) as conn:
        assert _count(conn, "go_record_events") == count_before_scope + 1
        assert conn.execute(
            "SELECT situacion,decidido_por FROM go_record_proposals WHERE id=%s",
            (scoped_id,),
        ).fetchone() == ("confirmada", actor)
        # Labor-chat decisions must not enter the legacy global chat history.
        # The official audit remains on the scoped proposal/event.
        assert conn.execute(
            "SELECT COUNT(*) FROM go_chat_turns"
        ).fetchone()[0] == legacy_turns_before
    assert flexible.decide(scoped_id, True, actor=actor,
                           conversation_id=convo)["phase"] == "resolved"

    # Explicit operator identity beats any budget suggested by a model.
    try:
        flexible.stage(
            {"intent": "record", "record_type": "medicion",
             "budget": "1190", "values": {"horas": 4}},
            "Registrá 4 horas en la obra 1093",
        )
    except flexible.InvalidProposal:
        pass
    else:
        raise AssertionError("conflicting work identity was accepted")

    # New categories are confirmed metadata, not migrations or arbitrary SQL.
    category = flexible.stage(
        {"intent": "define_type", "record_type": "parte_novedad",
         "schema": {"estado": {"tipo": "texto", "obligatorio": True},
                    "detalle": {"tipo": "texto", "obligatorio": True}}},
        "Quiero registrar novedades con estado y detalle",
    )
    assert flexible.decide(category["proposal_id"], True)["phase"] == "decision_confirmed"
    item = flexible.stage(
        {"intent": "record", "record_type": "parte_novedad",
         "budget": "1093",
         "values": {"estado": "previsto", "detalle": "Trabajo programado"}},
        "Para obra 1093, trabajo previsto",
    )
    assert flexible.decide(item["proposal_id"], True)["phase"] == "decision_confirmed"
    with psycopg.connect(os.environ["GO_DATABASE_URL"]) as conn:
        item_id = conn.execute(
            "SELECT id FROM go_record_events WHERE propuesta_id=%s",
            (item["proposal_id"],),
        ).fetchone()[0]
    revised = flexible.stage(
        {"intent": "correct", "record_type": "parte_novedad",
         "budget": "1093", "replaces": str(item_id),
         "values": {"estado": "realizado"}},
        "La obra 1093 ya está realizada; corregí el estado",
    )
    assert flexible.decide(revised["proposal_id"], True)["phase"] == "decision_confirmed"
    with psycopg.connect(os.environ["GO_DATABASE_URL"]) as conn:
        rows = conn.execute(
            "SELECT datos,reemplaza FROM go_record_events WHERE id=%s OR reemplaza=%s",
            (item_id, item_id),
        ).fetchall()
        assert len(rows) == 2
        assert any(data["estado"] == "previsto" and replaces is None
                   for data, replaces in rows)
        assert any(data == {"estado": "realizado", "detalle": "Trabajo programado"}
                   and replaces == item_id for data, replaces in rows)

    # Cross-check the shared IAchat SELECT-only adapter sees the confirmed state,
    # but not the superseded values, using a distinct restricted database role.
    evidence = official_context("¿Qué pasó en la obra 1093?")
    assert '"horas": 12' in evidence
    assert '"horas": 10' not in evidence
    assert '"estado": "realizado"' in evidence
    assert '"estado": "previsto"' not in evidence

    # A confirmed category may gain new attributes without invalidating
    # corrections to immutable events created under an earlier schema.
    historic_type = "versionado_control"
    v1 = flexible.stage(
        {"intent": "define_type", "record_type": historic_type,
         "schema": {"detalle": {"tipo": "texto", "obligatorio": True}}},
        "Definí control versionado con detalle",
    )
    assert flexible.decide(v1["proposal_id"], True)["phase"] == "decision_confirmed"
    old = flexible.stage(
        {"intent": "record", "record_type": historic_type, "budget": "1093",
         "values": {"detalle": "Previsto"}},
        "Registrá control previsto en obra 1093",
    )
    assert flexible.decide(old["proposal_id"], True)["phase"] == "decision_confirmed"
    with psycopg.connect(os.environ["GO_DATABASE_URL"]) as conn:
        old_id = conn.execute(
            "SELECT id FROM go_record_events WHERE propuesta_id=%s",
            (old["proposal_id"],),
        ).fetchone()[0]

    v2 = flexible.stage(
        {"intent": "define_type", "record_type": historic_type,
         "schema": {"detalle": {"tipo": "texto", "obligatorio": True},
                    "inspector": {"tipo": "texto", "obligatorio": False}}},
        "Agregá inspector a la categoría",
    )
    assert flexible.decide(v2["proposal_id"], True)["phase"] == "decision_confirmed"
    old_correction = flexible.stage(
        {"intent": "correct", "record_type": historic_type, "budget": "1093",
         "replaces": str(old_id), "values": {"detalle": "Realizado"}},
        "Corregí a realizado el control anterior de obra 1093",
    )
    assert flexible.decide(old_correction["proposal_id"], True)["phase"] == "decision_confirmed"
    with psycopg.connect(os.environ["GO_DATABASE_URL"]) as conn:
        assert conn.execute(
            "SELECT version,datos,reemplaza FROM go_record_events WHERE propuesta_id=%s",
            (old_correction["proposal_id"],),
        ).fetchone() == (1, {"detalle": "Realizado"}, old_id)
        assert conn.execute(
            "SELECT version,datos FROM go_record_events WHERE id=%s",
            (old_id,),
        ).fetchone() == (1, {"detalle": "Previsto"})
        assert conn.execute(
            "SELECT MAX(version) FROM go_record_types WHERE nombre=%s",
            (historic_type,),
        ).fetchone() == (2,)

    print("GO_FLEXIBLE_CONFIRM_CONTRACT=passed_real_postgres16_no_oracle_no_inference")


if __name__ == "__main__":
    main()
