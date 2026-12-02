# database/

| Path | Contents |
|---|---|
| `schemas/schema_postgresql.sql` | Full PostgreSQL DDL rendered from the Alembic migrations (`alembic upgrade head --sql`), kept for review and DBA tooling. |
| `migrations/` | Points to the canonical migration scripts in `services/api/alembic/versions/`. They live next to the models so `alembic revision --autogenerate` and the API image work out of the box. |
| `seeds/` | Seeding is code-driven and idempotent: `services/api/app/services/seed.py` (roles, permissions, 6 built-in categories, AI model registry with licence status, system config), run by `python -m app.cli seed`. |

See `docs/database/README.md` for the table catalogue and conventions.
