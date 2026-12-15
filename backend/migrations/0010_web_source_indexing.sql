-- Dedicated storage for public IIT/ISB website content; PDF document tables are unchanged.
BEGIN;

CREATE TABLE public.web_sources (
    id UUID PRIMARY KEY,
    canonical_url VARCHAR(2048) NOT NULL,
    domain VARCHAR(253) NOT NULL,
    institution VARCHAR(8) NOT NULL,
    title TEXT,
    content_type VARCHAR(8) NOT NULL,
    content_sha256 CHAR(64),
    content_version INTEGER NOT NULL DEFAULT 1,
    status VARCHAR(16) NOT NULL DEFAULT 'pending',
    last_crawled_at TIMESTAMPTZ,
    last_indexed_at TIMESTAMPTZ,
    error_code VARCHAR(100),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_web_sources_canonical_url UNIQUE (canonical_url),
    CONSTRAINT ck_web_sources_official_domain CHECK (
        (domain = 'iit.tn' AND institution = 'IIT'
         AND canonical_url ~ '^https://(www[.])?iit[.]tn(/.*)?$')
        OR
        (domain = 'isb.tn' AND institution = 'ISB'
         AND canonical_url ~ '^https://(www[.])?isb[.]tn(/.*)?$')
    ),
    CONSTRAINT ck_web_sources_title CHECK (
        title IS NULL OR length(btrim(title)) > 0
    ),
    CONSTRAINT ck_web_sources_content_type CHECK (
        content_type IN ('html', 'pdf')
    ),
    CONSTRAINT ck_web_sources_content_sha256 CHECK (
        content_sha256 IS NULL OR content_sha256 ~ '^[0-9a-f]{64}$'
    ),
    CONSTRAINT ck_web_sources_content_version CHECK (
        content_version >= 1
    ),
    CONSTRAINT ck_web_sources_status CHECK (
        status IN ('pending', 'indexed', 'failed')
    ),
    CONSTRAINT ck_web_sources_error_code CHECK (
        error_code IS NULL OR error_code ~ '^[a-z0-9_]{1,100}$'
    )
);

CREATE INDEX ix_web_sources_domain_status
    ON public.web_sources (domain, status);

CREATE INDEX ix_web_sources_content_sha256
    ON public.web_sources (content_sha256);

CREATE TABLE public.web_chunks (
    chunk_id UUID PRIMARY KEY,
    source_id UUID NOT NULL
        REFERENCES public.web_sources(id) ON DELETE CASCADE,
    source_version INTEGER NOT NULL,
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    section_title TEXT,
    page_start INTEGER,
    page_end INTEGER,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    embedding_model VARCHAR(200) NOT NULL,
    embedding vector(768) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_web_chunks_source_version CHECK (source_version >= 1),
    CONSTRAINT ck_web_chunks_chunk_index CHECK (chunk_index >= 0),
    CONSTRAINT ck_web_chunks_content CHECK (length(btrim(content)) > 0),
    CONSTRAINT ck_web_chunks_page_start CHECK (
        page_start IS NULL OR page_start >= 1
    ),
    CONSTRAINT ck_web_chunks_page_end CHECK (
        page_end IS NULL OR page_end >= 1
    ),
    CONSTRAINT ck_web_chunks_page_range CHECK (
        page_start IS NULL OR page_end IS NULL OR page_end >= page_start
    ),
    CONSTRAINT ck_web_chunks_metadata_object CHECK (
        jsonb_typeof(metadata) = 'object'
    ),
    CONSTRAINT ck_web_chunks_embedding_model CHECK (
        length(btrim(embedding_model)) > 0
    ),
    CONSTRAINT uq_web_chunks_source_version_index
        UNIQUE (source_id, source_version, chunk_index)
);

CREATE INDEX ix_web_chunks_source_version
    ON public.web_chunks (source_id, source_version);

CREATE INDEX ix_web_chunks_metadata
    ON public.web_chunks USING GIN (metadata jsonb_path_ops);

COMMIT;

-- Manual rollback, if required: DROP TABLE public.web_chunks; DROP TABLE public.web_sources;
