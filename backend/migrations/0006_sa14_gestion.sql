-- SA-14 : Tables de gestion (préinscription, compléments, QCM adaptatif & entretiens).
-- Prérequis : appliquer après 0001_users_profiles.sql (SA-17) et 0002_sa12_catalogue.sql (SA-12).
-- PostgreSQL 12+ (cible principale PostgreSQL 16).

BEGIN;

CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA public;

DO $$
BEGIN
    IF to_regtype('public.statut_dossier') IS NULL THEN
        CREATE TYPE public.statut_dossier AS ENUM (
            'soumis',
            'complement_demande',
            'accepte',
            'refuse'
        );
    END IF;
    IF to_regtype('public.statut_qcm') IS NULL THEN
        CREATE TYPE public.statut_qcm AS ENUM ('en_cours', 'termine');
    END IF;
    IF to_regtype('public.modalite_rdv') IS NULL THEN
        CREATE TYPE public.modalite_rdv AS ENUM ('presentiel', 'en_ligne');
    END IF;
    IF to_regtype('public.statut_rdv') IS NULL THEN
        CREATE TYPE public.statut_rdv AS ENUM ('propose', 'confirme', 'indisponible');
    END IF;
END
$$;

-- 1. Table des dossiers de candidature
CREATE TABLE public.dossier_candidature (
    id UUID PRIMARY KEY DEFAULT public.gen_random_uuid(),
    utilisateur_id UUID NOT NULL UNIQUE
        REFERENCES public.utilisateur (id) ON DELETE CASCADE,
    parcours_id INTEGER NOT NULL
        REFERENCES public.formations_parcours (id) ON DELETE RESTRICT,
    source_webhook_id VARCHAR(100) UNIQUE,
    donnees_admin_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    resume_ia JSONB,
    statut public.statut_dossier NOT NULL DEFAULT 'soumis',
    decision_par_admin_id UUID
        REFERENCES public.utilisateur (id) ON DELETE RESTRICT,
    commentaire_admin TEXT,
    soumis_le TIMESTAMPTZ NOT NULL DEFAULT now(),
    modifie_le TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_dossier_decision_admin CHECK (
        statut NOT IN ('accepte', 'refuse')
        OR decision_par_admin_id IS NOT NULL
    )
);

-- 2. Table des demandes de compléments d'information
CREATE TABLE public.dossier_complement (
    id UUID PRIMARY KEY DEFAULT public.gen_random_uuid(),
    dossier_id UUID NOT NULL
        REFERENCES public.dossier_candidature (id) ON DELETE CASCADE,
    demande_admin TEXT NOT NULL,
    reponse_candidat TEXT,
    piece_jointe_url VARCHAR(500),
    est_resolu BOOLEAN NOT NULL DEFAULT FALSE,
    cree_le TIMESTAMPTZ NOT NULL DEFAULT now(),
    repondu_le TIMESTAMPTZ
);

-- 3. Table des tentatives de QCM personnalisé
CREATE TABLE public.qcm_tentative (
    id UUID PRIMARY KEY DEFAULT public.gen_random_uuid(),
    dossier_id UUID NOT NULL
        REFERENCES public.dossier_candidature (id) ON DELETE CASCADE,
    parcours_cible_id INTEGER NOT NULL
        REFERENCES public.formations_parcours (id) ON DELETE RESTRICT,
    statut public.statut_qcm NOT NULL DEFAULT 'en_cours',
    derniere_question_idx INTEGER NOT NULL DEFAULT 0,
    nb_total_questions INTEGER NOT NULL,
    score_pourcentage NUMERIC(5, 2),
    synthese_acquis_ia TEXT,
    cree_le TIMESTAMPTZ NOT NULL DEFAULT now(),
    modifie_le TIMESTAMPTZ NOT NULL DEFAULT now(),
    termine_le TIMESTAMPTZ,
    CONSTRAINT ck_qcm_total CHECK (nb_total_questions > 0),
    CONSTRAINT ck_qcm_index CHECK (
        derniere_question_idx >= 0
        AND derniere_question_idx <= nb_total_questions
    ),
    CONSTRAINT ck_qcm_score CHECK (
        score_pourcentage IS NULL
        OR score_pourcentage BETWEEN 0 AND 100
    ),
    CONSTRAINT ck_qcm_statut_termine CHECK (
        (statut = 'en_cours' AND termine_le IS NULL)
        OR (statut = 'termine' AND termine_le IS NOT NULL)
    )
);

-- 4. Table des questions et réponses sauvegardées du QCM
CREATE TABLE public.qcm_question (
    id UUID PRIMARY KEY DEFAULT public.gen_random_uuid(),
    tentative_id UUID NOT NULL
        REFERENCES public.qcm_tentative (id) ON DELETE CASCADE,
    ordre INTEGER NOT NULL
        CONSTRAINT ck_question_ordre CHECK (ordre >= 1),
    enonce TEXT NOT NULL,
    options_json JSONB NOT NULL,
    bonne_option_id VARCHAR(10) NOT NULL,
    reponse_candidat_id VARCHAR(10),
    est_correcte BOOLEAN,
    CONSTRAINT uq_tentative_ordre UNIQUE (tentative_id, ordre)
);

-- 5. Table des rendez-vous d'entretien
CREATE TABLE public.rendez_vous (
    id UUID PRIMARY KEY DEFAULT public.gen_random_uuid(),
    dossier_id UUID NOT NULL
        REFERENCES public.dossier_candidature (id) ON DELETE CASCADE,
    admin_id UUID
        REFERENCES public.utilisateur (id) ON DELETE RESTRICT,
    date_heure_debut TIMESTAMPTZ NOT NULL,
    date_heure_fin TIMESTAMPTZ NOT NULL,
    modalite public.modalite_rdv NOT NULL DEFAULT 'presentiel',
    lien_ou_salle VARCHAR(255),
    valide_par_admin BOOLEAN NOT NULL DEFAULT FALSE,
    statut public.statut_rdv NOT NULL DEFAULT 'propose',
    motif_indisponibilite TEXT,
    cree_le TIMESTAMPTZ NOT NULL DEFAULT now(),
    modifie_le TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_rdv_horaires CHECK (date_heure_fin > date_heure_debut),
    CONSTRAINT ck_rdv_validation_admin CHECK (
        (valide_par_admin = FALSE AND statut = 'propose' AND admin_id IS NULL)
        OR (valide_par_admin = TRUE AND admin_id IS NOT NULL)
    ),
    CONSTRAINT ck_rdv_indisponible_motif CHECK (
        statut <> 'indisponible'
        OR (motif_indisponibilite IS NOT NULL AND length(trim(motif_indisponibilite)) > 0)
    ),
    CONSTRAINT ck_rdv_confirme_lieu CHECK (
        statut <> 'confirme'
        OR (lien_ou_salle IS NOT NULL AND length(trim(lien_ou_salle)) > 0)
    )
);

-- ============================================================================
-- Triggers de contrôle des rôles (cohérence avec SA-13 / SA-17)
-- ============================================================================

CREATE OR REPLACE FUNCTION public.verifier_roles_dossier()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    role_cand public.role_utilisateur;
    role_adm public.role_utilisateur;
BEGIN
    SELECT role INTO role_cand FROM public.utilisateur WHERE id = NEW.utilisateur_id;
    IF role_cand IS DISTINCT FROM 'candidat'::public.role_utilisateur THEN
        RAISE EXCEPTION 'Un dossier de candidature doit appartenir a un utilisateur de role candidat'
            USING ERRCODE = '23514';
    END IF;

    IF NEW.decision_par_admin_id IS NOT NULL THEN
        SELECT role INTO role_adm FROM public.utilisateur WHERE id = NEW.decision_par_admin_id;
        IF role_adm IS DISTINCT FROM 'admin'::public.role_utilisateur THEN
            RAISE EXCEPTION 'La decision sur un dossier doit etre prise par un utilisateur de role admin'
                USING ERRCODE = '23514';
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_verifier_roles_dossier
    BEFORE INSERT OR UPDATE OF utilisateur_id, decision_par_admin_id ON public.dossier_candidature
    FOR EACH ROW
    EXECUTE FUNCTION public.verifier_roles_dossier();

CREATE OR REPLACE FUNCTION public.verifier_admin_rdv()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    role_adm public.role_utilisateur;
BEGIN
    IF NEW.admin_id IS NOT NULL THEN
        SELECT role INTO role_adm FROM public.utilisateur WHERE id = NEW.admin_id;
        IF role_adm IS DISTINCT FROM 'admin'::public.role_utilisateur THEN
            RAISE EXCEPTION 'Un rendez-vous ne peut etre confirme que par un utilisateur de role admin'
                USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_verifier_admin_rdv
    BEFORE INSERT OR UPDATE OF admin_id ON public.rendez_vous
    FOR EACH ROW
    EXECUTE FUNCTION public.verifier_admin_rdv();

-- ============================================================================
-- Index et Triggers d'audit (réutilisation de public.mettre_a_jour_modifie_le)
-- ============================================================================

CREATE INDEX ix_dossier_statut ON public.dossier_candidature (statut);
CREATE INDEX ix_dossier_parcours ON public.dossier_candidature (parcours_id);
CREATE INDEX ix_dossier_decision_admin ON public.dossier_candidature (decision_par_admin_id);
CREATE INDEX ix_complement_dossier ON public.dossier_complement (dossier_id);
CREATE INDEX ix_qcm_tentative_dossier ON public.qcm_tentative (dossier_id);
CREATE INDEX ix_rdv_dossier_statut ON public.rendez_vous (dossier_id, statut);
CREATE INDEX ix_rdv_admin ON public.rendez_vous (admin_id);

CREATE TRIGGER trg_dossier_modifie_le
    BEFORE UPDATE ON public.dossier_candidature
    FOR EACH ROW
    EXECUTE FUNCTION public.mettre_a_jour_modifie_le();

CREATE TRIGGER trg_qcm_tentative_modifie_le
    BEFORE UPDATE ON public.qcm_tentative
    FOR EACH ROW
    EXECUTE FUNCTION public.mettre_a_jour_modifie_le();

CREATE TRIGGER trg_rdv_modifie_le
    BEFORE UPDATE ON public.rendez_vous
    FOR EACH ROW
    EXECUTE FUNCTION public.mettre_a_jour_modifie_le();

COMMIT;
