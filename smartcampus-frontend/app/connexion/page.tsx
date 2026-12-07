"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { LogoMark } from "@/components/site/Header";
import Button from "@/components/ui/button";
import { PasswordInput } from "@/components/ui/password-input";
import { loginSession, useSession } from "@/lib/admin/auth";
import { ROUTES } from "@/lib/routes";

const field = "h-11 w-full rounded-lg border border-line bg-surface px-3 text-sm text-ink";

function getRedirectTarget(role: "admin" | "candidat"): string {
  if (role === "admin") return ROUTES.dashboard;
  if (typeof window !== "undefined") {
    const next = new URLSearchParams(window.location.search).get("next");
    if (next === "preinscription") return ROUTES.preinscription;
  }
  return ROUTES.home;
}

export default function ConnexionPage() {
  const router = useRouter();
  const user = useSession();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (user) {
      router.replace(getRedirectTarget(user.role));
    }
  }, [user, router]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    const result = await loginSession(email, password);
    setSubmitting(false);
    if (!result.ok) {
      setError(result.error);
      return;
    }
    router.replace(getRedirectTarget(result.user.role));
  }

  return (
    <div className="flex flex-1 items-center justify-center bg-paper px-5 py-16">
      <div className="w-full max-w-md rounded-xl border border-line bg-surface p-8">
        <div className="flex items-center gap-2 font-semibold text-ink">
          <LogoMark />
          SmartCampus AI
        </div>
        <h1 className="mt-6 text-2xl font-semibold tracking-tight text-ink">Se connecter</h1>
        <p className="mt-2 text-sm text-muted">
          Connectez-vous avec votre compte SmartCampus.
        </p>

        <form onSubmit={submit} className="mt-6 space-y-4">
          <div>
            <label htmlFor="email" className="mb-1 block text-sm font-medium text-ink">
              Adresse e-mail
            </label>
            <input id="email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} className={field} />
          </div>
          <div>
            <div className="mb-1 flex items-center justify-between gap-2">
              <label htmlFor="password" className="block text-sm font-medium text-ink">
                Mot de passe
              </label>
              <Link
                href={ROUTES.motDePasseOublie}
                className="text-xs font-medium text-iit hover:underline"
              >
                Mot de passe oublié ?
              </Link>
            </div>
            <PasswordInput id="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} className={field} />
          </div>
          {error ? (
            <p role="alert" className="text-sm text-danger">
              {error}
            </p>
          ) : null}
          <Button type="submit" className="w-full" disabled={submitting}>
            {submitting ? "Connexion…" : "Se connecter"}
          </Button>
        </form>
        <div className="mt-5 space-y-2 text-sm text-muted">
          <p>
            Vous n’avez pas de compte ?{" "}
            <Link href={ROUTES.inscription} className="font-medium text-iit hover:underline">
              Créer un compte candidat
            </Link>
          </p>
          <p>
            <Link href={ROUTES.home} className="hover:text-ink">
              ← Retour à l’accueil
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
