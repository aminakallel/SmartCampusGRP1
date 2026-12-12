-- SA-49: durable processing state for each official document version.
BEGIN;

CREATE TABLE public.document_processing_states (
    document_id UUID NOT NULL,
    document_version INTEGER NOT NULL,
    source_sha256 CHAR(64) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'pending',
    attempt_count INTEGER NOT NULL DEFAULT 0,
    extraction_status VARCHAR(16),
    warnings JSONB NOT NULL DEFAULT '[]'::jsonb,
    error_code VARCHAR(100),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    CONSTRAINT pk_document_processing_states PRIMARY KEY (document_id, document_version),
    CONSTRAINT fk_document_processing_document FOREIGN KEY (document_id)
        REFERENCES public.documents_officiels(id) ON DELETE CASCADE,
    CONSTRAINT ck_document_processing_version CHECK (document_version >= 1),
    CONSTRAINT ck_document_processing_sha_hex
        CHECK (source_sha256 ~ '^[0-9a-fA-F]{64}$'),
    CONSTRAINT ck_document_processing_status
        CHECK (status IN ('pending', 'processing', 'indexed', 'failed')),
    CONSTRAINT ck_document_processing_attempts CHECK (attempt_count >= 0),
    CONSTRAINT ck_document_processing_warnings_array
        CHECK (jsonb_typeof(warnings) = 'array'),
    CONSTRAINT ck_document_processing_extraction_status
        CHECK (extraction_status IS NULL OR extraction_status IN ('complete', 'partial', 'invalid'))
);

COMMIT;
