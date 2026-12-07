"use client";

import { useEffect, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import Button from "@/components/ui/button";
import { Container } from "@/components/ui/container";
import { PasswordInput } from "@/components/ui/password-input";
import { changePassword, useSession, verifySession } from "@/lib/admin/auth";
import { ROUTES } from "@/lib/routes";

const field =
  "h-11 w-full rounded-lg border border-line bg-surface px-3 text-sm text-ink";

export default function ChangePasswordPage() {
  const router = useRouter();
  const user = useSession();
  const [verified, setVerified] = useState(false);
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (user === undefined) return;
    if (!user) {
      router.replace(ROUTES.connexion);
      return;
    }

    let active = true;
    verifySession().then((verifiedUser) => {
      if (!active) return;
      if (!verifiedUser) {
        router.replace(ROUTES.connexion);
        return;
      }
      setVerified(true);
    });
    return () => {
      active = false;
    };
  }, [user, router]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSuccess("");

    if (newPassword.length < 12) {
      setError("Le nouveau mot de passe doit contenir au moins 12 caractères.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setError("Les deux nouveaux mots de passe ne correspondent pas.");
      return;
    }

    setSubmitting(true);
    const result = await changePassword(currentPassword, newPassword);
    setSubmitting(false);

    if (!result.ok) {
      setError(result.error);
      return;
    }
    setCurrentPassword("");
    setNewPassword("");
    setConfirmPassword("");
    setSuccess(result.message);
  }

  if (!user || !verified) return null;

  return (
    <Container className="flex flex-1 flex-col gap-6 py-10 sm:py-14">
      <header>
        <h1 className="text-3xl font-semibold tracking-tight text-ink">
          Changer le mot de passe
        </h1>
        <p className="mt-2 text-sm text-muted">
          Saisissez votre mot de passe actuel, puis choisissez-en un nouveau
          d’au moins 12 caractères.
        </p>
      </header>

      <form
        onSubmit={submit}
        className="w-full max-w-lg space-y-4 rounded-xl border border-line bg-surface p-6"
      >
        <div>
          <label
            htmlFor="current-password"
            className="mb-1 block text-sm font-medium text-ink"
          >
            Mot de passe actuel
          </label>
          <PasswordInput
            id="current-password"
            autoComplete="current-password"
            required
            maxLength={1024}
            value={currentPassword}
            onChange={(event) => setCurrentPassword(event.target.value)}
            className={field}
          />
        </div>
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
            onChange={(event) => setNewPassword(event.target.value)}
            className={field}
          />
        </div>
        <div>
          <label
            htmlFor="confirm-password"
            className="mb-1 block text-sm font-medium text-ink"
          >
            Confirmer le nouveau mot de passe
          </label>
          <PasswordInput
            id="confirm-password"
            autoComplete="new-password"
            required
            minLength={12}
            maxLength={1024}
            value={confirmPassword}
            onChange={(event) => setConfirmPassword(event.target.value)}
            className={field}
          />
        </div>

        {error ? (
          <p role="alert" className="text-sm text-danger">
            {error}
          </p>
        ) : null}
        {success ? (
          <p role="status" className="text-sm text-success">
            {success}
          </p>
        ) : null}

        <Button type="submit" className="w-full" disabled={submitting}>
          {submitting ? "Enregistrement…" : "Changer le mot de passe"}
        </Button>
      </form>
    </Container>
  );
}
