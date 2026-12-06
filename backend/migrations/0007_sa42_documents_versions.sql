-- SA-42: track each uploaded file revision. Existing documents start at version 1.
BEGIN;

ALTER TABLE public.documents_officiels
    ADD COLUMN version INTEGER NOT NULL DEFAULT 1,
    ADD CONSTRAINT ck_documents_officiels_version CHECK (version >= 1);

COMMIT;
