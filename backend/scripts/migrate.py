"""Apply ordered PostgreSQL SQL migrations and record successful versions."""

from __future__ import annotations

import os
from pathlib import Path

import psycopg
from sqlalchemy.engine import make_url

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"


def _database_url() -> str:
    value = os.environ.get("DATABASE_URL", "").strip()
    if not value:
        from app.core.config import get_settings

        value = get_settings().database_url
    if value.startswith("postgresql+psycopg://"):
        value = value.replace("postgresql+psycopg://", "postgresql://", 1)
    url = make_url(value)
    if url.drivername not in {"postgresql", "postgres"}:
        raise RuntimeError("Migrations require a PostgreSQL DATABASE_URL")
    if url.host and url.host.lower() in {"localhost", "127.0.0.1", "::1"} and url.port in (None, 5432):
        raise RuntimeError("Refusing to run migrations against local port 5432")
    return value


def apply_migrations(database_url: str | None = None) -> list[str]:
    """Apply unapplied files in lexical order. Each migration owns its transaction."""
    url = database_url or _database_url()
    if url.startswith("postgresql+psycopg://"):
        url = url.replace("postgresql+psycopg://", "postgresql://", 1)
    applied: list[str] = []
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS public.schema_migrations (
                   version VARCHAR(255) PRIMARY KEY,
                   applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
               )"""
        )
        known = {
            row[0]
            for row in connection.execute(
                "SELECT version FROM public.schema_migrations"
            ).fetchall()
        }
        base_version = "0001_users_profiles.sql"
        if base_version not in known:
            existing_base = connection.execute("""
                SELECT to_regclass('public.utilisateur') IS NOT NULL
                   AND to_regclass('public.profil_candidat') IS NOT NULL
                   AND to_regclass('public.session_visiteur') IS NOT NULL
                   AND to_regclass('public.resultat_scolaire') IS NOT NULL
                   AND to_regclass('public.interet') IS NOT NULL
                   AND to_regclass('public.profil_interet') IS NOT NULL
            """).fetchone()[0]
            if existing_base:
                connection.execute(
                    "INSERT INTO public.schema_migrations (version) VALUES (%s)",
                    (base_version,),
                )
                known.add(base_version)
        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            if path.name in known:
                continue
            sql = path.read_text(encoding="utf-8")
            # Use psycopg's simple-query protocol for the multi-statement SQL
            # file, which owns its explicit BEGIN/COMMIT transaction.
            connection.execute(sql, prepare=False)
            connection.execute(
                "INSERT INTO public.schema_migrations (version) VALUES (%s)",
                (path.name,),
            )
            applied.append(path.name)
    return applied


def main() -> None:
    try:
        applied = apply_migrations()
    except Exception as exc:
        raise SystemExit(
            f"Migration failed ({type(exc).__name__}). Check PostgreSQL availability and migration logs."
        ) from None
    print("Applied migrations: " + (", ".join(applied) if applied else "already up to date"))


if __name__ == "__main__":
    main()
