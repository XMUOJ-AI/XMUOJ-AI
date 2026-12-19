"""One-off bootstrap container for the dedicated compact stack. OJ never receives the postgres password."""
import os
import sys

import psycopg2


def main():
    params = {"host": "oj-postgres", "dbname": os.environ["POSTGRES_DB"], "connect_timeout": 5}
    secret = os.environ["APP_DB_PASSWORD"]
    with psycopg2.connect(**params, user="postgres", password=os.environ["POSTGRES_PASSWORD"]) as admin, admin.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = 'xmuoj_app'")
        if cursor.fetchone() is None:
            cursor.execute("CREATE ROLE xmuoj_app LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB PASSWORD %s", [secret])
        cursor.execute("GRANT USAGE, CREATE ON SCHEMA public TO xmuoj_app")
        cursor.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        cursor.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
        if cursor.fetchone():
            cursor.execute("CREATE EXTENSION IF NOT EXISTS vector")
            print("pgvector available")
        else:
            print("Continuing with lexical retrieval")
    with psycopg2.connect(**params, user="xmuoj_app", password=secret) as app, app.cursor() as cursor:
        cursor.execute("SELECT rolsuper, rolcreaterole, rolcreatedb FROM pg_roles WHERE rolname=current_user")
        if any(cursor.fetchone()):
            raise RuntimeError("App account must be unprivileged")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit("Database bootstrap failed (" + type(exc).__name__ + "). Check the dedicated database and original credentials.")
