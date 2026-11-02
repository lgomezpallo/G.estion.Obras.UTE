"""Fail-closed, catalog-only check of the labor PostgreSQL reader's effective grants.

Invoked as systemd ExecStartPre with the dedicated labor EnvironmentFile.
No work rows are read, no DDL/DML is executed, and no DSN is logged.
"""
from __future__ import annotations

import os
import sys


def main() -> int:
    dsn = os.environ.get("GO_WORK_READONLY_DSN", "")
    if not dsn:
        print("GO_STAGE_DB_GRANTS=blocked reason=dsn_missing")
        return 1
    try:
        import psycopg
        with psycopg.connect(
            dsn, connect_timeout=5, options="-c default_transaction_read_only=on"
        ) as conn:
            with conn.cursor() as cur:
                cur.execute("SHOW transaction_read_only")
                if cur.fetchone()[0] != "on":
                    raise ValueError("transaction_not_readonly")
                cur.execute("""
                    SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls
                    FROM pg_roles WHERE rolname = current_user
                """)
                flags = cur.fetchone()
                if flags is None or any(flags):
                    raise ValueError("reader_role_privileged")
                cur.execute("""
                    SELECT has_database_privilege(current_user, current_database(), 'CREATE'),
                           has_schema_privilege(current_user, 'public', 'CREATE')
                """)
                if any(cur.fetchone()):
                    raise ValueError("reader_can_create_objects")
                cur.execute("""
                    SELECT c.oid, c.relname, c.relkind
                    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'public' AND c.relkind IN ('r','p','v','m','f','S')
                """)
                objects = cur.fetchall()
                labor_tables = 0
                for oid, name, kind in objects:
                    if kind == "S":
                        cur.execute("""
                            SELECT has_sequence_privilege(current_user, %s::oid, 'USAGE'),
                                   has_sequence_privilege(current_user, %s::oid, 'UPDATE')
                        """, (oid, oid))
                        if any(cur.fetchone()):
                            raise ValueError("reader_can_advance_sequence")
                        continue
                    cur.execute("""
                        SELECT has_table_privilege(current_user, %s::oid, 'INSERT'),
                               has_table_privilege(current_user, %s::oid, 'UPDATE'),
                               has_table_privilege(current_user, %s::oid, 'DELETE'),
                               has_table_privilege(current_user, %s::oid, 'TRUNCATE'),
                               has_table_privilege(current_user, %s::oid, 'TRIGGER')
                    """, (oid, oid, oid, oid, oid))
                    if any(cur.fetchone()):
                        raise ValueError("reader_can_modify_table")
                    if name.startswith("go_"):
                        labor_tables += 1
                        cur.execute("SELECT has_table_privilege(current_user, %s::oid, 'SELECT')", (oid,))
                        if not cur.fetchone()[0]:
                            raise ValueError("reader_missing_go_select")
                if not labor_tables:
                    raise ValueError("labor_schema_not_found")
    except ValueError as exc:
        print("GO_STAGE_DB_GRANTS=blocked reason=" + str(exc))
        return 1
    except Exception:
        # psycopg errors can include DSNs or SQL fragments. Never print them.
        print("GO_STAGE_DB_GRANTS=blocked reason=connection_or_catalog_check_failed")
        return 1
    print("GO_STAGE_DB_GRANTS=verified_readonly_catalog_only")
    return 0


if __name__ == "__main__":
    sys.exit(main())
