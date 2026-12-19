-- SA-55: indexed PostgreSQL FTS vectors for document and official web chunks.
-- unaccent is a trusted PostgreSQL extension; installing it requires CREATE
-- on this database. The immutable wrapper is required by expression indexes.
BEGIN;

CREATE EXTENSION IF NOT EXISTS unaccent WITH SCHEMA public;

CREATE OR REPLACE FUNCTION public.hybrid_unaccent(value text)
RETURNS text
LANGUAGE sql
IMMUTABLE
PARALLEL SAFE
STRICT
AS $$
    SELECT public.unaccent('public.unaccent'::regdictionary, value)
$$;

CREATE INDEX ix_document_chunks_fts_french
    ON public.document_chunks USING GIN ((
        setweight(to_tsvector('french'::regconfig,
            public.hybrid_unaccent(content)), 'A') ||
        setweight(to_tsvector('french'::regconfig,
            public.hybrid_unaccent(coalesce(section, ''))), 'B')
    ));
CREATE INDEX ix_document_chunks_fts_english
    ON public.document_chunks USING GIN ((
        setweight(to_tsvector('english'::regconfig,
            public.hybrid_unaccent(content)), 'A') ||
        setweight(to_tsvector('english'::regconfig,
            public.hybrid_unaccent(coalesce(section, ''))), 'B')
    ));
CREATE INDEX ix_document_chunks_fts_simple
    ON public.document_chunks USING GIN ((
        setweight(to_tsvector('simple'::regconfig,
            public.hybrid_unaccent(content)), 'A') ||
        setweight(to_tsvector('simple'::regconfig,
            public.hybrid_unaccent(coalesce(section, ''))), 'B')
    ));

CREATE INDEX ix_web_chunks_fts_french
    ON public.web_chunks USING GIN ((
        setweight(to_tsvector('french'::regconfig,
            public.hybrid_unaccent(content)), 'A') ||
        setweight(to_tsvector('french'::regconfig,
            public.hybrid_unaccent(coalesce(section_title, ''))), 'B')
    ));
CREATE INDEX ix_web_chunks_fts_english
    ON public.web_chunks USING GIN ((
        setweight(to_tsvector('english'::regconfig,
            public.hybrid_unaccent(content)), 'A') ||
        setweight(to_tsvector('english'::regconfig,
            public.hybrid_unaccent(coalesce(section_title, ''))), 'B')
    ));
CREATE INDEX ix_web_chunks_fts_simple
    ON public.web_chunks USING GIN ((
        setweight(to_tsvector('simple'::regconfig,
            public.hybrid_unaccent(content)), 'A') ||
        setweight(to_tsvector('simple'::regconfig,
            public.hybrid_unaccent(coalesce(section_title, ''))), 'B')
    ));

COMMIT;
