"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { Badge } from "@/components/ui/badge";
import Button, { buttonStyles } from "@/components/ui/button";
import { Container } from "@/components/ui/container";
import { useSession } from "@/lib/admin/auth";
import {
  DOSSIER_STATUT_TONE,
  findDossierByEmail,
  submitCandidatePreinscription,
  useDossiers,
} from "@/lib/admin/dossiers";
import { useAllProgrammes, useHydrated } from "@/lib/admin/store";
import { ROUTES } from "@/lib/routes";
import type { Etablissement } from "@/types";

const selectClass =
  "h-11 w-full rounded-lg border border-line bg-surface px-3.5 text-sm text-ink";

export default function PreinscriptionPage() {
  const user = useSession();
  const hydrated = useHydrated();
  const dossiers = useDossiers();
  const programmes = useAllProgrammes().filter((p) => p.statut === "publiee");

  const [etablissement, setEtablissement] = useState<Etablissement>("IIT");
  const filteredProgrammes = programmes.filter(
    (p) => p.etablissement === etablissement,
  );
  const [formation, setFormation] = useState("");
  const [duplicateError, setDuplicateError] = useState("");

  const selectedFormation =
    formation && filteredProgrammes.some((p) => p.nom === formation)
      ? formation
      : (filteredProgrammes[0]?.nom ?? "");

  if (user === undefined) {
    return <div className="min-h-[60vh] bg-paper" aria-busy="true" />;
  }

  if (!user) {
    return (
      <Container className="flex flex-1 items-center justify-center py-16">
        <div className="w-full max-w-lg rounded-xl border border-line bg-surface p-8 text-center">
          <Badge tone="warning">Compte requis</Badge>
          <h1 className="mt-4 text-2xl font-semibold tracking-tight text-ink">
            Inscrivez-vous pour vous préinscrire
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-muted">
            Un utilisateur normal ne peut effectuer une préinscription qu’une fois
            connecté avec son compte candidat.
          </p>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            <Link
              href={`${ROUTES.inscription}?next=preinscription`}
              className={buttonStyles("primary", "md")}
            >
              Créer un compte
            </Link>
            <Link
              href={`${ROUTES.connexion}?next=preinscription`}
              className={buttonStyles("secondary", "md")}
            >
              Se connecter
            </Link>
          </div>
        </div>
      </Container>
    );
  }

  if (user.role !== "candidat") {
    return (
      <Container className="flex flex-1 items-center justify-center py-16">
        <div className="w-full max-w-lg rounded-xl border border-line bg-surface p-8 text-center">
          <Badge tone="neutral">Compte administrateur</Badge>
          <h1 className="mt-4 text-2xl font-semibold tracking-tight text-ink">
            Espace réservé aux candidats
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-muted">
            La préinscription est réservée aux comptes candidat. Gérez les dossiers depuis le tableau de bord administrateur.
          </p>
          <div className="mt-6 flex justify-center">
            <Link href={ROUTES.dashboard} className={buttonStyles("primary", "md")}>
              Accéder au tableau de bord
            </Link>
          </div>
        </div>
      </Container>
    );
  }

  const existingDossier = findDossierByEmail(dossiers, user.email);

  if (existingDossier) {
    return (
      <Container className="flex flex-1 items-center justify-center py-14">
        <div className="w-full max-w-xl rounded-xl border border-line bg-surface p-8">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Badge tone={DOSSIER_STATUT_TONE[existingDossier.statut]}>
              {existingDossier.statut}
            </Badge>
            <span className="text-xs text-muted">
              Mis à jour le {existingDossier.misAJour}
            </span>
          </div>

          <h1 className="mt-4 text-2xl font-semibold tracking-tight text-ink">
            Préinscription déjà effectuée
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-muted">
            Vous avez déjà soumis votre demande de préinscription. Chaque
            candidat ne peut effectuer qu’une seule préinscription.
          </p>

          <dl className="mt-6 space-y-3 rounded-xl border border-line bg-paper p-5 text-sm">
            <div className="flex justify-between gap-4">
              <dt className="text-muted">Candidat</dt>
              <dd className="font-medium text-ink">{existingDossier.candidat}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-muted">E-mail</dt>
              <dd className="text-ink">{existingDossier.email}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-muted">Établissement</dt>
              <dd className="font-medium text-ink">{existingDossier.etablissement}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-muted">Formation</dt>
              <dd className="text-right font-medium text-ink">
                {existingDossier.formation}
              </dd>
            </div>
          </dl>

          <div className="mt-6 flex justify-end">
            <Link href={ROUTES.home} className={buttonStyles("primary", "sm")}>
              Retour à l’accueil
            </Link>
          </div>
        </div>
      </Container>
    );
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!user || !selectedFormation) return;
    const result = submitCandidatePreinscription({
      candidat: user.nom,
      email: user.email,
      etablissement,
      formation: selectedFormation,
    });
    if (!result.created) {
      setDuplicateError("Vous avez déjà effectué une préinscription.");
    }
  }

  return (
    <Container className="flex flex-1 items-center justify-center py-14">
      <div className="w-full max-w-xl rounded-xl border border-line bg-surface p-8">
        <Badge tone="success">Compte vérifié · {user.nom}</Badge>
        <h1 className="mt-4 text-2xl font-semibold tracking-tight text-ink">
          Formulaire de préinscription
        </h1>
        <p className="mt-2 text-sm text-muted">
          Votre dossier sera transmis à l’administrateur pour suivi (une seule
          préinscription autorisée par compte).
        </p>

        <form onSubmit={handleSubmit} className="mt-6 space-y-4">
          <div className="rounded-lg border border-line bg-paper px-4 py-3 text-sm">
            <p className="font-medium text-ink">{user.nom}</p>
            <p className="text-muted">{user.email}</p>
          </div>

          <div className="flex flex-col gap-1.5">
            <label htmlFor="pre-etab" className="text-sm font-medium text-ink">
              Établissement
            </label>
            <select
              id="pre-etab"
              value={etablissement}
              onChange={(e) => {
                setEtablissement(e.target.value as Etablissement);
                setFormation("");
              }}
              className={selectClass}
            >
              <option value="IIT">
                IIT — Institut International de Technologie
              </option>
              <option value="ISB">
                ISB — International School of Business
              </option>
            </select>
          </div>

          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="pre-formation"
              className="text-sm font-medium text-ink"
            >
              Formation souhaitée
            </label>
            <select
              id="pre-formation"
              value={selectedFormation}
              onChange={(e) => setFormation(e.target.value)}
              disabled={!hydrated || filteredProgrammes.length === 0}
              className={selectClass}
            >
              {filteredProgrammes.map((p) => (
                <option key={p.id} value={p.nom}>
                  {p.nom} ({p.niveau})
                </option>
              ))}
            </select>
          </div>

          {duplicateError ? (
            <p role="alert" className="text-sm text-danger">
              {duplicateError}
            </p>
          ) : null}

          <div className="flex items-center justify-between gap-3 pt-2">
            <Link
              href={ROUTES.home}
              className="text-sm text-muted hover:text-ink"
            >
              ← Retour à l’accueil
            </Link>
            <Button type="submit" disabled={!selectedFormation}>
              Confirmer ma préinscription
            </Button>
          </div>
        </form>
      </div>
    </Container>
  );
}
