-- SA-12 catalogue tables used by the SA-18 demonstration loader.
-- PostgreSQL built-in types only; independent of pgvector and SA-17 tables.
-- Review and apply only to an isolated/test database after team approval.

BEGIN;

CREATE TABLE public.etablissements (
    id SERIAL PRIMARY KEY,
    code VARCHAR(20) NOT NULL,
    nom VARCHAR(150) NOT NULL,
    ville VARCHAR(100) NOT NULL,
    site_web VARCHAR(255),
    est_actif BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT uq_etablissements_code UNIQUE (code)
);

CREATE TABLE public.formations_parcours (
    id SERIAL PRIMARY KEY,
    etablissement_id INTEGER NOT NULL,
    code_parcours VARCHAR(40) NOT NULL,
    type_parcours VARCHAR(30) NOT NULL,
    titre VARCHAR(200) NOT NULL,
    duree_semestres SMALLINT NOT NULL,
    resume TEXT NOT NULL,
    objectifs_pedagogiques TEXT,
    debouches TEXT,
    modalite VARCHAR(50) NOT NULL,
    langue_enseignement VARCHAR(50) NOT NULL,
    tags_interets JSONB NOT NULL DEFAULT '[]'::jsonb,
    statut VARCHAR(20) NOT NULL DEFAULT 'BROUILLON',
    source_reference VARCHAR(255) NOT NULL,
    source_url VARCHAR(255),
    derniere_synchro_at TIMESTAMPTZ,
    CONSTRAINT fk_formations_parcours_etablissement
        FOREIGN KEY (etablissement_id)
        REFERENCES public.etablissements (id),
    CONSTRAINT uq_formations_parcours_code UNIQUE (code_parcours),
    CONSTRAINT ck_formations_parcours_duree
        CHECK (duree_semestres BETWEEN 1 AND 20),
    CONSTRAINT ck_formations_parcours_type_upper
        CHECK (type_parcours = upper(type_parcours)),
    CONSTRAINT ck_formations_parcours_statut
        CHECK (statut IN ('BROUILLON', 'PUBLIE', 'ARCHIVE')),
    CONSTRAINT ck_formations_parcours_tags_array
        CHECK (jsonb_typeof(tags_interets) = 'array')
);

CREATE TABLE public.criteres_admission (
    id SERIAL PRIMARY KEY,
    parcours_id INTEGER NOT NULL,
    niveau_requis VARCHAR(100) NOT NULL,
    filieres_acceptees JSONB NOT NULL DEFAULT '[]'::jsonb,
    score_ou_moyenne_min NUMERIC(5,2),
    prerequis_matieres TEXT,
    modalites_admission TEXT,
    priorite SMALLINT NOT NULL DEFAULT 1,
    CONSTRAINT fk_criteres_admission_parcours
        FOREIGN KEY (parcours_id)
        REFERENCES public.formations_parcours (id),
    CONSTRAINT ck_criteres_admission_score
        CHECK (score_ou_moyenne_min IS NULL OR score_ou_moyenne_min BETWEEN 0 AND 999.99),
    CONSTRAINT ck_criteres_admission_priorite
        CHECK (priorite BETWEEN 1 AND 32767),
    CONSTRAINT ck_criteres_admission_filieres_array
        CHECK (jsonb_typeof(filieres_acceptees) = 'array')
);

CREATE INDEX ix_formations_parcours_etablissement_id
    ON public.formations_parcours (etablissement_id);
CREATE INDEX ix_criteres_admission_parcours_id
    ON public.criteres_admission (parcours_id);

COMMIT;
