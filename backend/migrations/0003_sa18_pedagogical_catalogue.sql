-- SA-18 pedagogical catalogue structures.
-- Additive only: depends on SA-12 formations_parcours and does not alter prior migrations.
-- Apply only after review, on an isolated database.

BEGIN;

CREATE TABLE public.specialites (
    id SERIAL PRIMARY KEY,
    formation_id INTEGER NOT NULL,
    code VARCHAR(40) NOT NULL,
    libelle VARCHAR(160) NOT NULL,
    origine_donnee VARCHAR(10) NOT NULL,
    source_reference VARCHAR(255) NOT NULL,
    source_url VARCHAR(255),
    seed_key VARCHAR(100) NOT NULL,
    CONSTRAINT fk_specialites_formation
        FOREIGN KEY (formation_id)
        REFERENCES public.formations_parcours (id),
    CONSTRAINT uq_specialites_formation_code UNIQUE (formation_id, code),
    CONSTRAINT uq_specialites_formation_id UNIQUE (formation_id, id),
    CONSTRAINT uq_specialites_seed_key UNIQUE (seed_key),
    CONSTRAINT ck_specialites_origine
        CHECK (origine_donnee IN ('OFFICIEL', 'DEMO'))
);

CREATE TABLE public.programmes_pedagogiques (
    id SERIAL PRIMARY KEY,
    formation_id INTEGER NOT NULL,
    specialite_id INTEGER,
    code_programme VARCHAR(40) NOT NULL,
    intitule VARCHAR(200) NOT NULL,
    annee_academique VARCHAR(20),
    origine_donnee VARCHAR(10) NOT NULL,
    source_reference VARCHAR(255) NOT NULL,
    source_url VARCHAR(255),
    seed_key VARCHAR(100) NOT NULL,
    CONSTRAINT fk_programmes_pedagogiques_formation
        FOREIGN KEY (formation_id)
        REFERENCES public.formations_parcours (id),
    CONSTRAINT fk_programmes_pedagogiques_specialite_formation
        FOREIGN KEY (formation_id, specialite_id)
        REFERENCES public.specialites (formation_id, id),
    CONSTRAINT uq_programmes_pedagogiques_seed_key UNIQUE (seed_key),
    CONSTRAINT ck_programmes_pedagogiques_origine
        CHECK (origine_donnee IN ('OFFICIEL', 'DEMO'))
);

CREATE TABLE public.semestres (
    id SERIAL PRIMARY KEY,
    programme_pedagogique_id INTEGER NOT NULL,
    numero SMALLINT NOT NULL,
    intitule VARCHAR(120) NOT NULL,
    origine_donnee VARCHAR(10) NOT NULL,
    source_reference VARCHAR(255) NOT NULL,
    source_url VARCHAR(255),
    seed_key VARCHAR(100) NOT NULL,
    CONSTRAINT fk_semestres_programme
        FOREIGN KEY (programme_pedagogique_id)
        REFERENCES public.programmes_pedagogiques (id),
    CONSTRAINT uq_semestres_programme_numero UNIQUE (programme_pedagogique_id, numero),
    CONSTRAINT uq_semestres_seed_key UNIQUE (seed_key),
    CONSTRAINT ck_semestres_numero CHECK (numero BETWEEN 1 AND 20),
    CONSTRAINT ck_semestres_origine CHECK (origine_donnee IN ('OFFICIEL', 'DEMO'))
);

CREATE TABLE public.modules (
    id SERIAL PRIMARY KEY,
    semestre_id INTEGER NOT NULL,
    code VARCHAR(40) NOT NULL,
    intitule VARCHAR(160) NOT NULL,
    ordre SMALLINT NOT NULL,
    origine_donnee VARCHAR(10) NOT NULL,
    source_reference VARCHAR(255) NOT NULL,
    source_url VARCHAR(255),
    seed_key VARCHAR(100) NOT NULL,
    CONSTRAINT fk_modules_semestre
        FOREIGN KEY (semestre_id)
        REFERENCES public.semestres (id),
    CONSTRAINT uq_modules_semestre_code UNIQUE (semestre_id, code),
    CONSTRAINT uq_modules_seed_key UNIQUE (seed_key),
    CONSTRAINT ck_modules_ordre CHECK (ordre >= 1),
    CONSTRAINT ck_modules_origine CHECK (origine_donnee IN ('OFFICIEL', 'DEMO'))
);

CREATE TABLE public.matieres (
    id SERIAL PRIMARY KEY,
    module_id INTEGER NOT NULL,
    code VARCHAR(40) NOT NULL,
    intitule VARCHAR(180) NOT NULL,
    description TEXT,
    credits NUMERIC(5,2),
    origine_donnee VARCHAR(10) NOT NULL,
    source_reference VARCHAR(255) NOT NULL,
    source_url VARCHAR(255),
    seed_key VARCHAR(100) NOT NULL,
    CONSTRAINT fk_matieres_module
        FOREIGN KEY (module_id)
        REFERENCES public.modules (id),
    CONSTRAINT uq_matieres_module_code UNIQUE (module_id, code),
    CONSTRAINT uq_matieres_seed_key UNIQUE (seed_key),
    CONSTRAINT ck_matieres_credits CHECK (credits IS NULL OR credits >= 0),
    CONSTRAINT ck_matieres_origine CHECK (origine_donnee IN ('OFFICIEL', 'DEMO'))
);

CREATE INDEX ix_specialites_formation_id ON public.specialites (formation_id);
CREATE INDEX ix_programmes_pedagogiques_formation_id
    ON public.programmes_pedagogiques (formation_id);
CREATE INDEX ix_programmes_pedagogiques_specialite_id
    ON public.programmes_pedagogiques (specialite_id);
CREATE INDEX ix_semestres_programme_id ON public.semestres (programme_pedagogique_id);
CREATE INDEX ix_modules_semestre_id ON public.modules (semestre_id);
CREATE INDEX ix_matieres_module_id ON public.matieres (module_id);

COMMIT;
