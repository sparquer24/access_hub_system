"""Checks that the database matches the backend code: migration version, every table
and column the models use, and whether seed data is there yet.

check_db.sh / check_db.bat pipe this into a one-off backend container (python -), so it
sees the same code, migrations and DATABASE_URL as the backend. It only reads: no app
is created (no background jobs start) and the connection is read-only.
Exit code 0 = schema complete, 1 = something is missing, 2 = could not check.
"""
import importlib
import os
import sys

try:
    from alembic.script import ScriptDirectory
    from sqlalchemy import create_engine, inspect, text

    importlib.import_module("app.models")  # registers every model's table
    from app.extensions import db
except Exception as exc:  # wrong container or broken image
    print(f"[ERROR] Could not load the backend code: {exc}")
    sys.exit(2)

MIGRATIONS_DIR = os.path.join(os.getcwd(), "migrations")


def count_rows(conn, table, db_tables):
    if table not in db_tables:
        return None
    return conn.execute(text(f'SELECT count(*) FROM "{table}"')).scalar()


def main():
    url = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_DB_URL")
    if not url:
        print("[ERROR] DATABASE_URL is not set in this container.")
        return 2

    heads = sorted(ScriptDirectory(MIGRATIONS_DIR).get_heads())

    try:
        engine = create_engine(url)
        conn = engine.connect().execution_options(postgresql_readonly=True)
    except Exception as exc:
        print(f"[ERROR] Could not connect to the database: {exc}")
        return 2

    problems = []
    with conn:
        insp = inspect(conn)
        db_tables = set(insp.get_table_names(schema="public"))

        # 1. Migration version
        current = []
        if "alembic_version" in db_tables:
            current = sorted(r[0] for r in conn.execute(text("SELECT version_num FROM alembic_version")))
        if not current:
            version_line = "none (no migration has finished)"
            problems.append("No migration has finished. The backend runs them when it starts.")
        else:
            version_line = ", ".join(current)
            if current != heads:
                problems.append(f"Migrations stopped at {version_line}, the code is at {', '.join(heads)}.")

        # 2. Every table and column the models use
        model_tables = {name: t for name, t in db.metadata.tables.items() if t.schema in (None, "public")}
        missing_tables = sorted(set(model_tables) - db_tables)
        missing_columns = []
        for name in sorted(set(model_tables) & db_tables):
            have = {c["name"] for c in insp.get_columns(name, schema="public")}
            missing_columns += [f"{name}.{c.name}" for c in model_tables[name].columns if c.name not in have]
        if missing_tables:
            problems.append(f"{len(missing_tables)} table(s) missing: {', '.join(missing_tables)}")
        if missing_columns:
            problems.append(f"{len(missing_columns)} column(s) missing: {', '.join(missing_columns)}")

        # 3. Seed data (only reported, seeding is a separate step)
        roles = count_rows(conn, "roles", db_tables)
        users = count_rows(conn, "users", db_tables)
        orgs = count_rows(conn, "organizations", db_tables)

    ok = "OK" if not problems else "PROBLEM"
    present = len(set(model_tables) & db_tables)
    print(f"  Migration version : {version_line}")
    print(f"  Latest in code    : {', '.join(heads)}")
    print(f"  Tables            : {len(db_tables)} in the database; {present} of the {len(model_tables)} the app uses are there")
    print(f"  Columns           : {'all present' if not missing_columns else f'{len(missing_columns)} missing'}")
    if roles is None:
        print("  Seed data         : (tables not there yet)")
    else:
        seeded = "seeded" if roles and users else "not seeded yet"
        print(f"  Seed data         : {roles} roles, {users} users, {orgs} organizations ({seeded})")
    print()
    for p in problems:
        print(f"  - {p}")
    print(f"RESULT: {ok}")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
