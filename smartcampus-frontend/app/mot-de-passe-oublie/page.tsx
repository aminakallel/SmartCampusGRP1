"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { LogoMark } from "@/components/site/Header";
import Button, { buttonStyles } from "@/components/ui/button";
import { requestPasswordReset } from "@/lib/admin/auth";
import { ROUTES } from "@/lib/routes";

const field =
  "h-11 w-full rounded-lg border border-line bg-surface px-3 text-sm text-ink";

export default function MotDePasseOubliePage() {
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const [notFound, setNotFound] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<{
    message: string;
    devResetUrl: string | null;
  } | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setNotFound(false);
    setSubmitting(true);
    const response = await requestPasswordReset(email);
    setSubmitting(false);
    if (!response.ok) {
      setError(response.error);
      setNotFound(Boolean(response.notFound));
      return;
    }
    setResult({
      message: response.message,
      devResetUrl: response.devResetUrl,
    });
  }

  return (
    <div className="flex flex-1 items-center justify-center bg-paper px-5 py-16">
      <div className="w-full max-w-md rounded-xl border border-line bg-surface p-8">
        <div className="flex items-center gap-2 font-semibold text-ink">
          <LogoMark />
          SmartCampus AI
        </div>

        <h1 className="mt-6 text-2xl font-semibold tracking-tight text-ink">
          Mot de passe oublié
        </h1>
        <p className="mt-2 text-sm text-muted">
          Entrez votre adresse e-mail : un nouveau mot de passe fonctionnel vous
          sera envoyé par e-mail pour remplacer l’ancien.
        </p>

        {result ? (
          <div className="mt-6 space-y-4">
            <div
              role="status"
              className="rounded-lg border border-line bg-paper p-4 text-sm text-ink"
            >
              <p className="font-medium text-success">{result.message}</p>
              {!result.devResetUrl ? (
                <p className="mt-2 text-xs leading-relaxed text-muted">
                  Ouvrez l’e-mail reçu de{" "}
                  <strong>SmartCompusNAU@gmail.com</strong> : vous y trouverez
                  votre nouveau mot de passe utilisable tout de suite sur la
                  page de connexion (ainsi qu’un bouton si vous souhaitez le
                  personnaliser).
                </p>
              ) : null}
            </div>

            {result.devResetUrl ? (
              <div className="space-y-3 rounded-lg border border-line bg-surface-muted p-4 text-sm">
                <p className="font-medium text-ink">
                  Aperçu local de l’e-mail (SMTP indisponible)
                </p>
                <a
                  href={result.devResetUrl}
                  className={buttonStyles("primary", "sm", "w-full")}
                >
                  Ouvrir le lien de réinitialisation
                </a>
              </div>
            ) : (
              <Link
                href={ROUTES.connexion}
                className={buttonStyles("primary", "sm", "w-full")}
              >
                Se connecter avec le nouveau mot de passe
              </Link>
            )}

            <div className="pt-2 text-sm text-muted">
              <Link href={ROUTES.connexion} className="hover:text-ink">
                ← Retour à la connexion
              </Link>
            </div>
          </div>
        ) : (
          <form onSubmit={submit} className="mt-6 space-y-4">
            <div>
              <label
                htmlFor="reset-email"
                className="mb-1 block text-sm font-medium text-ink"
              >
                Adresse e-mail
              </label>
              <input
                id="reset-email"
                type="email"
                autoComplete="email"
                required
                placeholder="exemple@gmail.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className={field}
              />
            </div>

            {error ? (
              <div
                role="alert"
                className="space-y-3 rounded-lg border border-danger/30 bg-danger/5 p-3 text-sm text-danger"
              >
                <p>{error}</p>
                {notFound ? (
                  <Link
                    href={ROUTES.inscription}
                    className={buttonStyles("secondary", "sm", "w-full")}
                  >
                    Créer un compte candidat
                  </Link>
                ) : null}
              </div>
            ) : null}

            <Button type="submit" className="w-full" disabled={submitting}>
              {submitting ? "Envoi en cours…" : "Recevoir un nouveau mot de passe"}
            </Button>

            <p className="pt-2 text-sm text-muted">
              <Link href={ROUTES.connexion} className="hover:text-ink">
                ← Retour à la connexion
              </Link>
            </p>
          </form>
        )}
      </div>
    </div>
  );
}
