"use client";

import Link from "next/link";
import { useState, useSyncExternalStore, type FormEvent } from "react";
import { LogoMark } from "@/components/site/Header";
import Button, { buttonStyles } from "@/components/ui/button";
import { PasswordInput } from "@/components/ui/password-input";
import { confirmPasswordReset } from "@/lib/admin/auth";
import { ROUTES } from "@/lib/routes";

const field =
  "h-11 w-full rounded-lg border border-line bg-surface px-3 text-sm text-ink";

function subscribeNoop() {
  return () => {};
}

function getTokenSnapshot(): string {
  if (typeof window === "undefined") return "";
  const fragmentToken = new URLSearchParams(
    window.location.hash.slice(1),
  ).get("token");
  return (
    fragmentToken ??
    new URLSearchParams(window.location.search).get("token") ??
    ""
  );
}

export default function ReinitialiserMotDePassePage() {
  const urlToken = useSyncExternalStore(subscribeNoop, getTokenSnapshot, () => "");
  const [manualToken, setManualToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState("");
  const [successMessage, setSuccessMessage] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const activeToken = urlToken || manualToken.trim();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");

    if (!activeToken) {
      setError("Veuillez saisir ou coller le code reçu par e-mail.");
      return;
    }
    if (newPassword.length < 12) {
      setError("Le mot de passe doit contenir au moins 12 caractères.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setError("Les deux mots de passe ne correspondent pas.");
      return;
    }

    setSubmitting(true);
    const result = await confirmPasswordReset(activeToken, newPassword);
    setSubmitting(false);

    if (!result.ok) {
      setError(result.error);
      return;
    }
    window.history.replaceState(null, "", window.location.pathname);
    setSuccessMessage(result.message);
  }

  return (
    <div className="flex flex-1 items-center justify-center bg-paper px-5 py-16">
      <div className="w-full max-w-md rounded-xl border border-line bg-surface p-8">
        <div className="flex items-center gap-2 font-semibold text-ink">
          <LogoMark />
          SmartCampus AI
        </div>

        <h1 className="mt-6 text-2xl font-semibold tracking-tight text-ink">
          Nouveau mot de passe
        </h1>

        {successMessage ? (
          <div className="mt-6 space-y-4">
            <p
              role="status"
              className="rounded-lg border border-line bg-paper p-4 text-sm text-success"
            >
              {successMessage}
            </p>
            <Link
              href={ROUTES.connexion}
              className={buttonStyles("primary", "md", "w-full")}
            >
              Se connecter avec mon nouveau mot de passe
            </Link>
          </div>
        ) : (
          <>
            <p className="mt-2 text-sm text-muted">
              Définissez votre nouveau mot de passe (12 caractères minimum).
            </p>
            <form onSubmit={submit} className="mt-6 space-y-4">
              {!urlToken ? (
                <div>
                  <label
                    htmlFor="reset-token"
                    className="mb-1 block text-sm font-medium text-ink"
                  >
                    Code de réinitialisation reçu par e-mail
                  </label>
                  <input
                    id="reset-token"
                    type="text"
                    required
                    placeholder="Collez le code reçu dans l’e-mail"
                    value={manualToken}
                    onChange={(e) => setManualToken(e.target.value)}
                    className={field}
                  />
                </div>
              ) : null}

              <div>
                <label
                  htmlFor="new-password"
                  className="mb-1 block text-sm font-medium text-ink"
                >
                  Nouveau mot de passe
                </label>
                <PasswordInput
                  id="new-password"
                  autoComplete="new-password"
                  required
                  minLength={12}
                  maxLength={1024}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className={field}
                />
              </div>
              <div>
                <label
                  htmlFor="confirm-password"
                  className="mb-1 block text-sm font-medium text-ink"
                >
                  Confirmer le mot de passe
                </label>
                <PasswordInput
                  id="confirm-password"
                  autoComplete="new-password"
                  required
                  minLength={12}
                  maxLength={1024}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  className={field}
                />
              </div>

              {error ? (
                <p role="alert" className="text-sm text-danger">
                  {error}
                </p>
              ) : null}

              <Button type="submit" className="w-full" disabled={submitting}>
                {submitting ? "Enregistrement…" : "Changer le mot de passe"}
              </Button>

              <p className="pt-2 text-sm text-muted">
                <Link href={ROUTES.motDePasseOublie} className="hover:text-ink">
                  Demander un nouveau lien
                </Link>
              </p>
            </form>
          </>
        )}
      </div>
    </div>
  );
}
