import re
from pathlib import Path
from uuid import UUID

from sqlalchemy import CheckConstraint, UniqueConstraint, Uuid, create_engine
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects import sqlite
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.schema import CreateTable

from app.db.database import Base
from app.web_sources import WebChunk, WebSource
from app.web_sources.models import PgVector


def test_web_sources_package_exports_both_models():
    import app.web_sources as web_sources

    assert web_sources.__all__ == ["WebChunk", "WebSource"]
    assert web_sources.WebChunk is WebChunk
    assert web_sources.WebSource is WebSource


def test_web_source_model_uses_uuid_key_and_unique_canonical_url():
    table = WebSource.__table__

    assert isinstance(table.c.id.type, Uuid)
    assert table.c.id.primary_key
    assert isinstance(table.c.id.default.arg(None), UUID)
    assert table.c.canonical_url.nullable is False
    assert any(
        isinstance(constraint, UniqueConstraint)
        and tuple(column.name for column in constraint.columns)
        == ("canonical_url",)
        for constraint in table.constraints
    )


def test_web_source_metadata_can_be_created_with_sqlite():
    postgresql_ddl = str(
        CreateTable(WebSource.__table__).compile(dialect=postgresql.dialect())
    )
    source_ddl = str(
        CreateTable(WebSource.__table__).compile(dialect=sqlite.dialect())
    )
    assert "canonical_url ~" in postgresql_ddl
    assert "content_sha256 ~" in postgresql_ddl
    assert "error_code ~" in postgresql_ddl
    assert "canonical_url ~" not in source_ddl
    assert "content_sha256 ~" not in source_ddl
    assert "error_code ~" not in source_ddl

    engine = create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine)
    finally:
        engine.dispose()


def test_web_chunk_model_has_uuid_relationship_and_versioned_index_key():
    table = WebChunk.__table__
    foreign_key = next(iter(table.c.source_id.foreign_keys))

    assert isinstance(table.c.chunk_id.type, Uuid)
    assert table.c.chunk_id.primary_key
    assert foreign_key.target_fullname == "web_sources.id"
    assert foreign_key.ondelete == "CASCADE"
    assert WebChunk.source.property.mapper.class_ is WebSource
    assert WebSource.chunks.property.mapper.class_ is WebChunk
    assert any(
        isinstance(constraint, UniqueConstraint)
        and tuple(column.name for column in constraint.columns)
        == ("source_id", "source_version", "chunk_index")
        for constraint in table.constraints
    )


def test_web_chunk_model_uses_jsonb_and_a_768_dimension_vector():
    table = WebChunk.__table__
    embedding_type = table.c.embedding.type
    create_table_sql = str(
        CreateTable(table).compile(dialect=postgresql.dialect())
    )

    assert table.c.metadata.name == "metadata"
    assert isinstance(table.c.metadata.type.dialect_impl(postgresql.dialect()), JSONB)
    assert isinstance(embedding_type, PgVector)
    assert embedding_type.dimensions == 768
    assert "vector(768)" in create_table_sql.lower()


def test_web_models_declare_the_migration_indexes():
    source_indexes = {index.name for index in WebSource.__table__.indexes}
    chunk_indexes = {index.name for index in WebChunk.__table__.indexes}
    metadata_index = next(
        index
        for index in WebChunk.__table__.indexes
        if index.name == "ix_web_chunks_metadata"
    )

    assert source_indexes == {
        "ix_web_sources_domain_status",
        "ix_web_sources_content_sha256",
    }
    assert chunk_indexes == {
        "ix_web_chunks_source_version",
        "ix_web_chunks_metadata",
    }
    assert metadata_index.dialect_options["postgresql"]["using"] == "gin"
    assert (
        metadata_index.dialect_options["postgresql"]["ops"]["metadata"]
        == "jsonb_path_ops"
    )


def test_web_models_declare_required_status_content_and_page_constraints():
    source_checks = {
        str(constraint.sqltext)
        for constraint in WebSource.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    }
    chunk_checks = {
        str(constraint.sqltext)
        for constraint in WebChunk.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    }

    assert any(
        "institution" in check and "canonical_url" in check
        for check in source_checks
    )
    assert any(
        "content_type" in check and "'html'" in check and "'pdf'" in check
        for check in source_checks
    )
    assert any("content_sha256" in check for check in source_checks)
    assert any("status" in check and "indexed" in check for check in source_checks)
    assert any("error_code" in check for check in source_checks)
    assert any("source_version" in check for check in chunk_checks)
    assert any("chunk_index" in check for check in chunk_checks)
    assert any("page_start" in check and "page_end" in check for check in chunk_checks)


def test_web_source_migration_is_additive_and_uses_matching_vector_storage():
    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "0010_web_source_indexing.sql"
    )
    migration = migration_path.read_text(encoding="utf-8")
    created_tables = set(
        re.findall(
            r"(?im)^\s*CREATE\s+TABLE\s+public\.([a-z_]+)",
            migration,
        )
    )

    assert migration.startswith("-- Dedicated storage")
    assert "BEGIN;" in migration
    assert "COMMIT;" in migration
    assert created_tables == {"web_sources", "web_chunks"}
    assert "embedding vector(768) NOT NULL" in migration
    assert "UNIQUE (source_id, source_version, chunk_index)" in migration
    assert "REFERENCES public.web_sources(id) ON DELETE CASCADE" in migration

    source_statement = re.search(
        r"(?is)CREATE\s+TABLE\s+public\.web_sources\s*\((.*?)\n\);",
        migration,
    ).group(1)
    chunk_statement = re.search(
        r"(?is)CREATE\s+TABLE\s+public\.web_chunks\s*\((.*?)\n\);",
        migration,
    ).group(1)
    for model, statement in (
        (WebSource, source_statement),
        (WebChunk, chunk_statement),
    ):
        for column in model.__table__.columns:
            assert re.search(
                rf"(?im)^\s*{re.escape(column.name)}\s+",
                statement,
            )
        for constraint in model.__table__.constraints:
            if constraint.name:
                assert f"CONSTRAINT {constraint.name}" in statement
        for index in model.__table__.indexes:
            assert index.name in migration

    assert not re.search(
        r"(?im)^\s*ALTER\s+TABLE\s+public\.(documents_officiels|document_chunks)\b",
        migration,
    )
    assert not re.search(
        r"(?im)^\s*(?:UPDATE|DELETE|DROP)\s+(?:FROM\s+)?public\."
        r"(documents_officiels|document_chunks)\b",
        migration,
    )
