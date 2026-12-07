"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { LogoMark } from "@/components/site/Header";
import Button from "@/components/ui/button";
import { PasswordInput } from "@/components/ui/password-input";
import { registerSession } from "@/lib/admin/auth";
import { ROUTES } from "@/lib/routes";

const field =
  "h-11 w-full rounded-lg border border-line bg-surface px-3 text-sm text-ink";

export default function InscriptionPage() {
  const [prenom, setPrenom] = useState("");
  const [nom, setNom] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [created, setCreated] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    const result = await registerSession({ prenom, nom, email, password });
    setSubmitting(false);
    if (!result.ok) {
      setError(result.error);
      return;
    }
    setCreated(true);
  }

  return (
    <div className="flex flex-1 items-center justify-center bg-paper px-5 py-16">
      <div className="w-full max-w-md rounded-xl border border-line bg-surface p-8">
        <div className="flex items-center gap-2 font-semibold text-ink">
          <LogoMark />
          SmartCampus AI
        </div>
        {created ? (
          <>
            <h1 className="mt-6 text-2xl font-semibold tracking-tight text-ink">
              Votre compte candidat est créé
            </h1>
            <p className="mt-2 text-sm leading-6 text-muted">
              Vous êtes connecté. Vous pouvez maintenant accéder à la
              préinscription depuis l’accueil.
            </p>
            <Link href={ROUTES.home} className="mt-6 inline-flex">
              <Button>Continuer</Button>
            </Link>
          </>
        ) : (
          <>
            <h1 className="mt-6 text-2xl font-semibold tracking-tight text-ink">
              Créer un compte candidat
            </h1>
            <p className="mt-2 text-sm text-muted">
              La création de compte est ouverte à tout moment. Elle est
              réservée aux candidats.
            </p>
            <form onSubmit={submit} className="mt-6 space-y-4">
              <div>
                <label htmlFor="prenom" className="mb-1 block text-sm font-medium text-ink">
                  Prénom
                </label>
                <input
                  id="prenom"
                  autoComplete="given-name"
                  required
                  minLength={2}
                  maxLength={100}
                  value={prenom}
                  onChange={(event) => setPrenom(event.target.value)}
                  className={field}
                />
              </div>
              <div>
                <label htmlFor="nom" className="mb-1 block text-sm font-medium text-ink">
                  Nom
                </label>
                <input
                  id="nom"
                  autoComplete="family-name"
                  required
                  minLength={2}
                  maxLength={100}
                  value={nom}
                  onChange={(event) => setNom(event.target.value)}
                  className={field}
                />
              </div>
              <div>
                <label htmlFor="email" className="mb-1 block text-sm font-medium text-ink">
                  Adresse e-mail
                </label>
                <input
                  id="email"
                  type="email"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  className={field}
                />
              </div>
              <div>
                <label htmlFor="password" className="mb-1 block text-sm font-medium text-ink">
                  Mot de passe
                </label>
                <PasswordInput
                  id="password"
                  autoComplete="new-password"
                  required
                  minLength={12}
                  maxLength={1024}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  className={field}
                />
                <p className="mt-1 text-xs text-muted">
                  Au moins 12 caractères.
                </p>
              </div>
              {error ? (
                <p role="alert" className="text-sm text-danger">
                  {error}
                </p>
              ) : null}
              <Button type="submit" className="w-full" disabled={submitting}>
                {submitting ? "Création…" : "Créer mon compte"}
              </Button>
            </form>
            <p className="mt-5 text-sm text-muted">
              Vous avez déjà un compte ?{" "}
              <Link
                href={ROUTES.connexion}
                className="font-medium text-iit hover:underline"
              >
                Se connecter
              </Link>
            </p>
          </>
        )}
      </div>
    </div>
  );
}
