"""
Copy the per-service SQLite development databases into the one PostgreSQL
database the services use when it is running.

    py scripts\\migrate_sqlite_to_postgres.py            # dry run: counts only
    py scripts\\migrate_sqlite_to_postgres.py --apply    # copy

Safe to run more than once:
  * users, profiles and refresh tokens are keyed by UUID and skipped when present;
  * a scan is copied together with all of its child rows only when its id is not
    in PostgreSQL yet, so child rows are never duplicated.

Child tables (scan_results, evidence, ...) use integer ids that collide between
the four SQLite files, so those ids are dropped and PostgreSQL assigns new ones.
The SQLite files are only read, never changed.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "services" / "shared"))

from sqlalchemy import Integer, create_engine, inspect, select, text  # noqa: E402
from sqlalchemy.dialects.postgresql import insert as pg_insert  # noqa: E402

from factlens_common.db import DEFAULT_URL, _normalize  # noqa: E402
from factlens_common.schema import Base  # noqa: E402

SOURCES = [
    ROOT / "services" / "identity-service" / "factlens_identity.db",
    ROOT / "services" / "rumour-service" / "factlens_rumour.db",
    ROOT / "services" / "scam-service" / "factlens_scam.db",
    ROOT / "services" / "image-service" / "factlens_image.db",
]

USER_TABLES = ["users", "user_profiles", "refresh_tokens"]


def surrogate_int_pk(table) -> bool:
    pk = list(table.primary_key.columns)
    return len(pk) == 1 and isinstance(pk[0].type, Integer)


def read_rows(src_engine, table, where=None):
    """Rows of `table` from SQLite, typed through the shared schema."""
    present = {c["name"] for c in inspect(src_engine).get_columns(table.name)}
    cols = [c for c in table.columns if c.name in present]
    if surrogate_int_pk(table):
        cols = [c for c in cols if not c.primary_key]
    stmt = select(*cols)
    if where is not None:
        stmt = stmt.where(where)
    with src_engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(stmt)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="write to PostgreSQL (default: dry run)")
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL") or DEFAULT_URL)
    args = parser.parse_args()

    url = _normalize(args.database_url)
    if not url.startswith("postgresql"):
        print(f"Target is not PostgreSQL: {url}")
        return 2
    dst = create_engine(url, future=True)
    with dst.connect() as conn:
        conn.execute(text("SELECT 1"))
    print(f"Target: {url.split('@')[-1]}  ({'APPLY' if args.apply else 'dry run'})")

    if args.apply:
        Base.metadata.create_all(bind=dst)

    tables = {t.name: t for t in Base.metadata.sorted_tables}
    child_tables = [
        t for t in Base.metadata.sorted_tables
        if t.name not in USER_TABLES and t.name != "scans" and "scan_id" in t.c
    ]

    totals: dict[str, int] = {}
    for path in SOURCES:
        if not path.exists():
            print(f"- {path.name}: not found, skipped")
            continue
        src = create_engine(f"sqlite:///{path}", future=True)
        src_tables = set(inspect(src).get_table_names())
        print(f"- {path.name}")

        with dst.begin() as conn:
            # Users first: scans reference them only in the service layer, but
            # profiles and refresh tokens carry real foreign keys.
            for name in USER_TABLES:
                if name not in src_tables:
                    continue
                table = tables[name]
                rows = read_rows(src, table)
                if not rows:
                    continue
                pk = [c.name for c in table.primary_key.columns]
                existing = {
                    r[0] for r in conn.execute(select(table.c[pk[0]]))
                } if args.apply or inspect(dst).has_table(name) else set()
                new = [r for r in rows if r[pk[0]] not in existing]
                if args.apply and new:
                    conn.execute(pg_insert(table).on_conflict_do_nothing(), new)
                print(f"    {name:16s} {len(new):5d} new / {len(rows)} in file")
                totals[name] = totals.get(name, 0) + len(new)

            if "scans" not in src_tables:
                continue
            scans = tables["scans"]
            rows = read_rows(src, scans)
            existing = (
                {r[0] for r in conn.execute(select(scans.c.id))}
                if inspect(dst).has_table("scans") else set()
            )
            new_scans = [r for r in rows if r["id"] not in existing]
            new_ids = {r["id"] for r in new_scans}
            if args.apply and new_scans:
                conn.execute(pg_insert(scans).on_conflict_do_nothing(), new_scans)
            print(f"    {'scans':16s} {len(new_scans):5d} new / {len(rows)} in file")
            totals["scans"] = totals.get("scans", 0) + len(new_scans)

            for table in child_tables:
                if table.name not in src_tables or not new_ids:
                    continue
                child_rows = [r for r in read_rows(src, table) if r.get("scan_id") in new_ids]
                if args.apply and child_rows:
                    conn.execute(table.insert(), child_rows)
                print(f"    {table.name:16s} {len(child_rows):5d} new")
                totals[table.name] = totals.get(table.name, 0) + len(child_rows)

    print("\nTotals:", ", ".join(f"{k}={v}" for k, v in totals.items()) or "nothing to copy")
    if not args.apply:
        print("Dry run only. Re-run with --apply to copy.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
