BEGIN;

CREATE TABLE public.web_source_indexing_lease (
    lease_name TEXT PRIMARY KEY,
    owner_id UUID,
    fencing_token BIGINT NOT NULL DEFAULT 0,
    lease_expires_at TIMESTAMPTZ,
    CONSTRAINT web_source_indexing_lease_fencing_nonnegative
        CHECK (fencing_token >= 0),
    CONSTRAINT web_source_indexing_lease_owner_expiry_pair
        CHECK ((owner_id IS NULL) = (lease_expires_at IS NULL))
);

INSERT INTO public.web_source_indexing_lease
    (lease_name, owner_id, fencing_token, lease_expires_at)
VALUES
    ('official-web-source-indexing', NULL, 0, NULL);

COMMIT;
