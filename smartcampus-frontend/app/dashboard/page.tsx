"use client";

import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { Container } from "@/components/ui/container";
import { buttonStyles } from "@/components/ui/button";
import { useSession } from "@/lib/admin/auth";
import { useTranslation } from "@/lib/i18n";
import { ROUTES } from "@/lib/routes";
import DossiersDashboard from "./dossiers-dashboard";

export default function DashboardPage() {
  const user = useSession();
  const { t, dict } = useTranslation();
  const dash = dict.dashboard;

  if (!user || user.role !== "admin") return null;

  return (
    <Container className="flex flex-1 flex-col gap-8 py-10 sm:py-14">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-3xl font-semibold tracking-tight text-ink sm:text-4xl">
              {dash.title}
            </h1>
            <Badge tone="neutral">{t("common.demoData")}</Badge>
          </div>
          <p className="max-w-2xl text-base leading-relaxed text-muted">
            {dash.subtitle}
          </p>
        </div>
        <Link
          href={ROUTES.changePassword}
          className={buttonStyles("secondary", "sm")}
        >
          Changer le mot de passe
        </Link>
      </header>

      <DossiersDashboard />
    </Container>
  );
}
