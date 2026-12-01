"""Copy the Tenderlens database from SQLite to PostgreSQL.

    python -m app.migrate_to_postgres <sqlite_path> <postgres_url>

1. Applies the Alembic migrations to the (empty) PostgreSQL database.
2. Copies every table in foreign-key order, in batches, through the SQLAlchemy models (so booleans,
   JSON and datetimes convert correctly). FK checks are deferred for the load so self-references
   (buyers.parent_id) need no special ordering; this needs a superuser or the table owner.
3. Resets every id sequence to max(id), then compares row counts table by table.

Stop the API and background jobs first, so nothing writes to SQLite during the copy.
"""
from __future__ import annotations

import sys
import time

from sqlalchemy import create_engine, func, inspect, select, text

BATCH = 2000


def migrate(sqlite_path: str, pg_url: str) -> dict[str, tuple[int, int]]:
    import app.models  # noqa: F401  (registers every table on Base.metadata)
    from alembic import command
    from alembic.config import Config

    from app.bootstrap import BACKEND_DIR
    from app.core.db import Base

    src = create_engine(f"sqlite:///{sqlite_path}")
    dst = create_engine(pg_url)

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", pg_url)
    cfg.attributes["skip_logging"] = True
    command.upgrade(cfg, "head")

    tables = [t for t in Base.metadata.sorted_tables if t.name in inspect(src).get_table_names()]
    with dst.begin() as conn:
        existing = sum(conn.execute(select(func.count()).select_from(t)).scalar() or 0 for t in tables if t.name != "alembic_version")
        if existing:
            raise SystemExit(f"target database is not empty ({existing} rows) — refusing to overwrite")

    report: dict[str, tuple[int, int]] = {}
    with src.connect() as s, dst.begin() as d:
        d.execute(text("SET session_replication_role = replica"))  # defer FK triggers during the bulk load
        for t in tables:
            t0 = time.time()
            n = 0
            result = s.execution_options(stream_results=True).execute(select(t))
            while True:
                rows = result.fetchmany(BATCH)
                if not rows:
                    break
                d.execute(t.insert(), [dict(r._mapping) for r in rows])
                n += len(rows)
            print(f"  {t.name:28s} {n:>8} rows  {time.time() - t0:5.1f}s", flush=True)
        d.execute(text("SET session_replication_role = DEFAULT"))
        for t in tables:
            if "id" in t.c and t.c.id.autoincrement in (True, "auto") and t.c.id.type.python_type is int:
                d.execute(text(f"SELECT setval(pg_get_serial_sequence('{t.name}', 'id'), COALESCE((SELECT MAX(id) FROM {t.name}), 0) + 1, false)"))

    with src.connect() as s, dst.connect() as d:
        for t in tables:
            report[t.name] = (s.execute(select(func.count()).select_from(t)).scalar() or 0,
                              d.execute(select(func.count()).select_from(t)).scalar() or 0)
    return report


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    rep = migrate(sys.argv[1], sys.argv[2])
    bad = {k: v for k, v in rep.items() if v[0] != v[1]}
    print(f"{len(rep)} tables copied; " + ("all row counts match" if not bad else f"MISMATCH: {bad}"))
    sys.exit(1 if bad else 0)
