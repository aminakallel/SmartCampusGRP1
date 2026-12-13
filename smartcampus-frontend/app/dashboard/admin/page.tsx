"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge } from "@/components/ui/badge";
import Button from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Container } from "@/components/ui/container";
import { getAccessToken, ROLE_LABELS, useSession } from "@/lib/admin/auth";
import { useDossiers } from "@/lib/admin/dossiers";
import { useAllProgrammes, useAudit, useHydrated } from "@/lib/admin/store";
import { buildApiUrl } from "@/lib/api-client";
import { apiConfig } from "@/lib/config";
import { ROUTES } from "@/lib/routes";

interface BackendUser {
  id: string;
  nom: string;
  prenom: string;
  email: string;
  role: "admin" | "candidat";
  langue_preferee: string;
  est_actif: boolean;
}

interface BackendOverview {
  admin: BackendUser;
  store: "postgres" | "memory";
  total_users: number;
  total_admins: number;
  total_candidates: number;
}

export default function AdminManagementPage() {
  const user = useSession();
  const hydrated = useHydrated();
  const programmes = useAllProgrammes();
  const auditEntries = useAudit();
  const dossiers = useDossiers();

  const isApiMode = apiConfig.isConfigured;

  const [overview, setOverview] = useState<BackendOverview | null>(null);
  const [backendUsers, setBackendUsers] = useState<BackendUser[]>([]);
  const [apiError, setApiError] = useState("");

  useEffect(() => {
    if (!user || user.role !== "admin" || !isApiMode) return;
    const token = getAccessToken();
    if (!token) return;

    let cancelled = false;
    async function loadAdminData() {
      try {
        const headers = {
          Accept: "application/json",
          Authorization: `Bearer ${token}`,
        };
        const [overviewRes, usersRes] = await Promise.all([
          fetch(buildApiUrl("/api/v1/auth/admin/overview"), { headers }),
          fetch(buildApiUrl("/api/v1/auth/admin/users"), { headers }),
        ]);
        if (!overviewRes.ok || !usersRes.ok) {
          if (!cancelled) {
            setApiError("Impossible de charger les comptes depuis le backend.");
          }
          return;
        }
        const overviewData = (await overviewRes.json()) as BackendOverview;
        const usersData = (await usersRes.json()) as BackendUser[];
        if (!cancelled) {
          setOverview(overviewData);
          setBackendUsers(usersData);
          setApiError("");
        }
      } catch {
        if (!cancelled) {
          setApiError("Connexion au backend indisponible.");
        }
      }
    }
    loadAdminData();
    return () => {
      cancelled = true;
    };
  }, [user, isApiMode]);

  if (!user) return null;

  if (user.role !== "admin") {
    return (
      <Container className="flex flex-col items-start gap-4 py-12">
        <h1 className="text-2xl font-semibold text-ink">
          Accès réservé à l’administrateur
        </h1>
        <p className="text-sm text-muted">
          Votre rôle actuel ({ROLE_LABELS[user.role]}) ne permet pas d’accéder à
          l’administration.
        </p>
        <Link href={ROUTES.home}>
          <Button variant="secondary">Retour à l’accueil</Button>
        </Link>
      </Container>
    );
  }

  const publishedCount = programmes.filter((p) => p.statut === "publiee").length;
  const backendCandidates = backendUsers.filter((u) => u.role === "candidat");

  return (
    <Container className="flex flex-col gap-8 py-8 sm:py-10">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-3xl font-semibold tracking-tight text-ink">
              Administration
            </h1>
            <Badge tone={isApiMode ? "success" : "neutral"}>
              {isApiMode ? `Backend (${overview?.store ?? "API"})` : "Mode local"}
            </Badge>
          </div>
          <p className="mt-1 text-sm text-muted">
            Administrateur unique pour l’ensemble de la plateforme (IIT &amp; ISB) : formations, dossiers et candidats inscrits.
          </p>
        </div>
      </header>

      {apiError ? (
        <p
          role="alert"
          className="rounded-lg border border-line bg-surface px-4 py-3 text-sm text-danger"
        >
          {apiError}
        </p>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card className="p-4">
          <p className="text-xs text-muted">Formations publiées</p>
          <p className="mt-1 text-2xl font-semibold text-ink">
            {hydrated ? publishedCount : "–"}
          </p>
        </Card>
        <Card className="p-4">
          <p className="text-xs text-muted">Dossiers suivis</p>
          <p className="mt-1 text-2xl font-semibold text-ink">
            {hydrated ? dossiers.length : "–"}
          </p>
        </Card>
        <Card className="p-4">
          <p className="text-xs text-muted">Candidats inscrits</p>
          <p className="mt-1 text-2xl font-semibold text-ink">
            {overview?.total_candidates ?? "–"}
          </p>
        </Card>
        <Card className="p-4">
          <p className="text-xs text-muted">Entrées journal</p>
          <p className="mt-1 text-2xl font-semibold text-ink">
            {hydrated ? auditEntries.length : "–"}
          </p>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-[1fr_1.5fr]">
        <section className="rounded-xl border border-line bg-surface p-6">
          <h2 className="text-lg font-semibold text-ink">Administrateur actif</h2>
          <p className="mt-1 text-sm text-muted">
            Compte unique disposant de tous les droits de gestion sur l’IIT et l’ISB.
          </p>
          <div className="mt-4 space-y-2 rounded-lg border border-line bg-paper p-4 text-sm">
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-ink">{user.nom}</span>
              <Badge tone="success">Administrateur</Badge>
            </div>
            <p className="text-muted">{user.email}</p>
            <p className="text-xs text-muted">
              Périmètre : IIT &amp; ISB (accès complet)
            </p>
          </div>
        </section>

        <section className="rounded-xl border border-line bg-surface p-6">
          <h2 className="text-lg font-semibold text-ink">
            Candidats inscrits
          </h2>
          <p className="mt-1 text-sm text-muted">
            Comptes candidats enregistrés sur le backend et autorisés à effectuer une préinscription.
          </p>

          <div className="mt-4 overflow-x-auto">
            {backendCandidates.length === 0 ? (
              <p className="text-sm text-muted">
                Aucun candidat inscrit pour le moment.
              </p>
            ) : (
              <table className="w-full text-left text-sm">
                <thead className="border-b border-line text-xs text-muted">
                  <tr>
                    <th className="py-2 pr-3 font-medium">Nom</th>
                    <th className="py-2 pr-3 font-medium">E-mail</th>
                    <th className="py-2 font-medium">Statut</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {backendCandidates.map((u) => (
                    <tr key={u.id}>
                      <td className="py-2.5 pr-3 font-medium text-ink">
                        {u.prenom} {u.nom}
                      </td>
                      <td className="py-2.5 pr-3 text-muted">{u.email}</td>
                      <td className="py-2.5">
                        <Badge tone={u.est_actif ? "success" : "neutral"}>
                          {u.est_actif ? "Actif" : "Inactif"}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </section>
      </div>
    </Container>
  );
}
