# Migrations

Canonical location: `services/api/alembic/versions/`. Run `cd services/api && alembic upgrade head`.
The CI check `alembic check` fails if `app/models.py` and the migrations diverge.
