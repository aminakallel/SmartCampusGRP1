-- SA-41: metadata and lifecycle for official documents; PDF blobs stay in private storage.
BEGIN;

CREATE TABLE public.documents_officiels (
    id UUID PRIMARY KEY,
    titre VARCHAR(200) NOT NULL,
    description TEXT,
    categorie VARCHAR(80) NOT NULL,
    nom_fichier VARCHAR(255) NOT NULL,
    cle_stockage VARCHAR(80) NOT NULL UNIQUE,
    type_mime VARCHAR(100) NOT NULL DEFAULT 'application/pdf',
    taille_octets BIGINT NOT NULL,
    empreinte_sha256 CHAR(64) NOT NULL,
    statut VARCHAR(20) NOT NULL DEFAULT 'BROUILLON',
    cree_par UUID NOT NULL,
    cree_le TIMESTAMPTZ NOT NULL DEFAULT now(),
    modifie_le TIMESTAMPTZ NOT NULL DEFAULT now(),
    publie_le TIMESTAMPTZ,
    CONSTRAINT fk_documents_officiels_createur FOREIGN KEY (cree_par)
        REFERENCES public.utilisateur(id) ON DELETE RESTRICT,
    CONSTRAINT ck_documents_officiels_titre CHECK (length(btrim(titre)) > 0),
    CONSTRAINT ck_documents_officiels_taille CHECK (taille_octets BETWEEN 1 AND 20971520),
    CONSTRAINT ck_documents_officiels_mime CHECK (type_mime = 'application/pdf'),
    CONSTRAINT ck_documents_officiels_statut CHECK (statut IN ('BROUILLON', 'PUBLIE')),
    CONSTRAINT ck_documents_officiels_publication CHECK (
        (statut = 'PUBLIE' AND publie_le IS NOT NULL)
        OR (statut = 'BROUILLON' AND publie_le IS NULL)
    )
);

CREATE INDEX ix_documents_officiels_publication
    ON public.documents_officiels (statut, cree_le DESC);
CREATE INDEX ix_documents_officiels_createur
    ON public.documents_officiels (cree_par);

COMMIT;
