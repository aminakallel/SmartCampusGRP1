-- SA-46: exact cosine-search storage for SA-45 document chunks.
BEGIN;

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE public.document_chunks (
    chunk_id UUID PRIMARY KEY,
    document_id UUID NOT NULL REFERENCES public.documents_officiels(id) ON DELETE CASCADE,
    document_version INTEGER NOT NULL CHECK (document_version >= 1),
    chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
    content TEXT NOT NULL CHECK (length(btrim(content)) > 0),
    page_start INTEGER CHECK (page_start IS NULL OR page_start >= 1),
    page_end INTEGER CHECK (page_end IS NULL OR page_end >= 1),
    section TEXT,
    embedding_model VARCHAR(200) NOT NULL CHECK (length(btrim(embedding_model)) > 0),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    embedding vector(768) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_document_chunks_page_range CHECK (
        page_start IS NULL OR page_end IS NULL OR page_end >= page_start
    ),
    CONSTRAINT uq_document_chunks_version_index UNIQUE (document_id, document_version, chunk_index)
);

CREATE INDEX ix_document_chunks_document_version
    ON public.document_chunks (document_id, document_version);
CREATE INDEX ix_document_chunks_metadata
    ON public.document_chunks USING GIN (metadata jsonb_path_ops);

COMMIT;
