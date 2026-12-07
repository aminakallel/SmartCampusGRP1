-- SA-18: fictional demonstration tariffs for catalogue formations.
-- Additive migration; apply only to an isolated database after review.

BEGIN;

CREATE TABLE public.tarifs_formation (
    id SERIAL PRIMARY KEY,
    formation_id INTEGER NOT NULL,
    type_frais VARCHAR(30) NOT NULL,
    montant NUMERIC(12,3) NOT NULL,
    devise CHAR(3) NOT NULL,
    valide_du DATE NOT NULL,
    valide_jusqu_au DATE,
    origine_donnee VARCHAR(10) NOT NULL,
    source_reference VARCHAR(255) NOT NULL,
    source_url VARCHAR(255),
    seed_key VARCHAR(100) NOT NULL,
    CONSTRAINT fk_tarifs_formation_formation
        FOREIGN KEY (formation_id)
        REFERENCES public.formations_parcours (id)
        ON DELETE RESTRICT,
    CONSTRAINT uq_tarifs_formation_seed_key UNIQUE (seed_key),
    CONSTRAINT ck_tarifs_formation_type_frais
        CHECK (length(btrim(type_frais)) > 0),
    CONSTRAINT ck_tarifs_formation_montant
        CHECK (montant >= 0),
    CONSTRAINT ck_tarifs_formation_devise
        CHECK (devise ~ '^[A-Z]{3}$'),
    CONSTRAINT ck_tarifs_formation_validite
        CHECK (valide_jusqu_au IS NULL OR valide_jusqu_au >= valide_du),
    CONSTRAINT ck_tarifs_formation_origine
        CHECK (origine_donnee IN ('DEMO', 'OFFICIEL')),
    CONSTRAINT ck_tarifs_formation_demo_notice
        CHECK (
            origine_donnee <> 'DEMO'
            OR (
                source_reference ILIKE '%fictif%'
                AND source_reference ILIKE '%test%'
                AND source_reference ILIKE '%non officiel%'
            )
        )
);

CREATE INDEX ix_tarifs_formation_formation_id
    ON public.tarifs_formation (formation_id);

COMMIT;
