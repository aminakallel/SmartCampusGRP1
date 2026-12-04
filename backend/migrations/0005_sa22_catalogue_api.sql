-- SA-22: persist the public catalogue identity and represent unknown duration.
-- Additive/relaxing only. Existing SA-18 rows are not renamed or deleted.
-- ONE-TIME migration: do not rerun it. It intentionally fails if its schema
-- changes already exist; investigate drift instead of masking it with guards.
-- Apply after 0002_sa12_catalogue.sql in an isolated database first.

-- Preflight diagnostic: every currently published row will receive NULL in the
-- newly-added slug column. Review these rows and arrange an approved stable slug
-- mapping before exposing them. This migration never invents or backfills slugs.
SELECT id, code_parcours, titre
  FROM public.formations_parcours
 WHERE statut = 'PUBLIE'
 ORDER BY id;

BEGIN;

ALTER TABLE public.formations_parcours
    ADD COLUMN slug VARCHAR(255);

ALTER TABLE public.formations_parcours
    ALTER COLUMN duree_semestres DROP NOT NULL;

ALTER TABLE public.formations_parcours
    ADD CONSTRAINT uq_formations_parcours_slug UNIQUE (slug);

ALTER TABLE public.formations_parcours
    ADD CONSTRAINT ck_formations_parcours_slug_nonempty
    CHECK (slug IS NULL OR length(btrim(slug)) > 0);

-- Post-migration diagnostic: these published rows remain stored but are hidden
-- by the public repository until a stable slug is supplied by an approved map.
SELECT id, code_parcours, titre
  FROM public.formations_parcours
 WHERE statut = 'PUBLIE' AND slug IS NULL
 ORDER BY id;

COMMIT;
