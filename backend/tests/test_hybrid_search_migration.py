from pathlib import Path
import re


MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"


def test_hybrid_search_migration_is_next_and_detected_by_lexical_runner():
    paths = sorted(MIGRATIONS.glob("*.sql"))
    migration = MIGRATIONS / "0012_hybrid_search.sql"

    assert migration.exists()
    assert paths[-1].name == migration.name
    assert paths[-2].name == "0011_web_source_indexing_lease.sql"


def test_hybrid_search_migration_adds_language_specific_expression_gin_indexes():
    migration = (MIGRATIONS / "0012_hybrid_search.sql").read_text(encoding="utf-8")

    assert migration.startswith("-- SA-55:")
    assert "CREATE EXTENSION IF NOT EXISTS unaccent WITH SCHEMA public" in migration
    assert "CREATE OR REPLACE FUNCTION public.hybrid_unaccent" in migration
    assert "IMMUTABLE" in migration
    assert "to_tsvector('french'::regconfig" in migration
    assert "to_tsvector('english'::regconfig" in migration
    assert "to_tsvector('simple'::regconfig" in migration
    assert "coalesce(section, '')" in migration
    assert "coalesce(section_title, '')" in migration
    for table in ("document_chunks", "web_chunks"):
        for language in ("french", "english", "simple"):
            assert f"ix_{table}_fts_{language}" in migration
    # Each index key is a compound tsvector expression, so PostgreSQL's
    # CREATE INDEX grammar requires the expression to be parenthesized.
    assert migration.count("USING GIN ((") == 6
    assert migration.count("    ));") == 6
    assert re.search(r"(?im)^BEGIN;\s*$", migration)
    assert re.search(r"(?im)^COMMIT;\s*$", migration)
