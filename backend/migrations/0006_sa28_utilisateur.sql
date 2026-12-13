-- SA-13 / SA-28: utilisateur table aligned with seed_admin_demo.py and PostgresUserStore.
-- Additive/idempotent migration for isolated development/test databases.

BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'role_utilisateur') THEN
        CREATE TYPE public.role_utilisateur AS ENUM ('candidat', 'admin');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'langue_echange') THEN
        CREATE TYPE public.langue_echange AS ENUM ('fr', 'tunisien', 'arabizi');
    END IF;
END
$$;

CREATE TABLE IF NOT EXISTS public.utilisateur (
    id UUID PRIMARY KEY,
    nom VARCHAR(100) NOT NULL,
    prenom VARCHAR(100) NOT NULL,
    email VARCHAR(255) NOT NULL,
    mot_de_passe_hash VARCHAR(255) NOT NULL,
    role public.role_utilisateur NOT NULL DEFAULT 'candidat',
    langue_preferee public.langue_echange NOT NULL DEFAULT 'fr',
    est_actif BOOLEAN NOT NULL DEFAULT TRUE,
    derniere_connexion TIMESTAMPTZ,
    cree_le TIMESTAMPTZ NOT NULL DEFAULT now(),
    modifie_le TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_utilisateur_email_lower
    ON public.utilisateur (lower(email));

CREATE UNIQUE INDEX IF NOT EXISTS uq_utilisateur_single_admin
    ON public.utilisateur (role)
    WHERE role = 'admin';

COMMIT;
