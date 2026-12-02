"""Run the API test suite against a real PostgreSQL server (embedded via the `pgserver` package).

    .venv-backend/Scripts/python services/api/tests/run_postgres.py [pytest args]

Creates a throw-away database, runs pytest with IMS_TEST_DATABASE_URL, then drops it.
"""
import os
import pathlib
import subprocess
import sys
import tempfile
import uuid

import pgserver
import psycopg

HERE = pathlib.Path(__file__).resolve().parent


def main() -> int:
    srv = pgserver.get_server(os.path.join(tempfile.gettempdir(), "ims-pg"), cleanup_mode=None)
    admin_uri = srv.get_uri()
    db = f"ims_test_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin_uri, autocommit=True) as c:
        print(c.execute("select version()").fetchone()[0])
        c.execute(f'CREATE DATABASE "{db}"')
    url = admin_uri.rsplit("/", 1)[0].replace("postgresql://", "postgresql+psycopg://") + f"/{db}"
    try:
        return subprocess.call([sys.executable, "-m", "pytest", str(HERE), "-q", "-p", "no:warnings", *sys.argv[1:]],
                               cwd=HERE.parent, env={**os.environ, "IMS_TEST_DATABASE_URL": url})
    finally:
        with psycopg.connect(admin_uri, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)')


if __name__ == "__main__":
    sys.exit(main())
