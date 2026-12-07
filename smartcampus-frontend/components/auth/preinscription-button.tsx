"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { buttonStyles } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { verifySession, useSession } from "@/lib/admin/auth";
import { findDossierByEmail, useDossiers } from "@/lib/admin/dossiers";
import { appConfig } from "@/lib/config";
import { ROUTES } from "@/lib/routes";
import { cn } from "@/lib/cn";

interface PreinscriptionButtonProps {
  className?: string;
  iconOnly?: boolean;
}

export function PreinscriptionButton({
  className,
  iconOnly = false,
}: PreinscriptionButtonProps) {
  const router = useRouter();
  const user = useSession();
  const dossiers = useDossiers();
  const [dialogOpen, setDialogOpen] = useState(false);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState("");

  const existingDossier =
    user && user.role === "candidat"
      ? findDossierByEmail(dossiers, user.email)
      : undefined;

  async function continueToPreinscription() {
    setError("");
    if (user === undefined) {
      setError("Chargement de votre session. Réessayez dans un instant.");
      return;
    }
    if (!user) {
      setDialogOpen(true);
      return;
    }
    if (existingDossier) {
      router.push(ROUTES.preinscription);
      return;
    }

    setChecking(true);
    const verifiedUser = await verifySession();
    setChecking(false);
    if (!verifiedUser) {
      setError("Connectez-vous avec votre compte SmartCampus pour continuer.");
      setDialogOpen(true);
      return;
    }
    if (verifiedUser.role !== "candidat") {
      setError("La préinscription est réservée aux comptes candidat.");
      return;
    }
    if (findDossierByEmail(dossiers, verifiedUser.email)) {
      router.push(ROUTES.preinscription);
      return;
    }

    if (appConfig.preinscriptionUrl) {
      window.location.assign(appConfig.preinscriptionUrl);
    } else {
      router.push(ROUTES.preinscription);
    }
  }

  return (
    <>
      <button
        type="button"
        onClick={continueToPreinscription}
        disabled={checking}
        aria-label={
          iconOnly
            ? existingDossier
              ? "Voir ma préinscription"
              : "Accéder à la préinscription"
            : undefined
        }
        title={
          existingDossier
            ? `Déjà préinscrit (${existingDossier.statut})`
            : undefined
        }
        className={cn(
          buttonStyles(
            existingDossier ? "secondary" : "primary",
            iconOnly ? "sm" : "md",
          ),
          iconOnly && "h-10 w-10 !px-0",
          className,
        )}
      >
        {iconOnly ? (
          <Icon name="clipboard-check" size={18} />
        ) : existingDossier ? (
          `Déjà préinscrit (${existingDossier.statut})`
        ) : (
          <>
            {checking ? "Vérification…" : "Se préinscrire"}
            <span className="sr-only">
              {" "}
              (le formulaire s’ouvre sur le site de la faculté)
            </span>
          </>
        )}
      </button>
      {error ? (
        <p role="alert" className="mt-2 text-sm text-danger">
          {error}
        </p>
      ) : null}
      {dialogOpen ? (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-ink/50 p-4">
          <section
            role="dialog"
            aria-modal="true"
            aria-labelledby="preinscription-account-title"
            className="w-full max-w-md rounded-xl border border-line bg-surface p-6 shadow-xl"
          >
            <h2
              id="preinscription-account-title"
              className="text-xl font-semibold text-ink"
            >
              Connectez-vous pour continuer
            </h2>
            <p className="mt-2 text-sm leading-6 text-muted">
              Créez un compte candidat ou connectez-vous avant d’accéder au
              formulaire de préinscription.
            </p>
            <div className="mt-5 flex flex-wrap gap-3">
              <Link
                href={`${ROUTES.inscription}?next=preinscription`}
                onClick={() => setDialogOpen(false)}
                className={buttonStyles("primary", "sm")}
              >
                Créer un compte
              </Link>
              <Link
                href={`${ROUTES.connexion}?next=preinscription`}
                onClick={() => setDialogOpen(false)}
                className={buttonStyles("secondary", "sm")}
              >
                Se connecter
              </Link>
              <button
                type="button"
                onClick={() => setDialogOpen(false)}
                className={buttonStyles("ghost", "sm")}
              >
                Annuler
              </button>
            </div>
          </section>
        </div>
      ) : null}
    </>
  );
}
