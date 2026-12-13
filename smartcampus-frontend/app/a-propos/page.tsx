import type { Metadata } from "next";
import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { buttonStyles } from "@/components/ui/button";
import { Container } from "@/components/ui/container";
import { ROUTES } from "@/lib/routes";

export const metadata: Metadata = {
  title: "À propos de SmartCampus AI",
  description:
    "Découvrez SmartCampus AI, une interface autonome de démonstration pour explorer les formations IIT et ISB.",
};

export default function AboutPage() {
  return (
    <Container className="py-10 sm:py-14">
      <div className="max-w-3xl">
        <Badge tone="neutral">IIT · ISB · Sfax</Badge>
        <h1 className="mt-4 text-3xl font-semibold tracking-tight text-ink sm:text-4xl">
          À propos de SmartCampus AI
        </h1>
        <p className="mt-4 text-lg leading-7 text-muted">
          Une interface d’orientation pour aider les futurs étudiants à
          découvrir les formations de l’Institut International de Technologie
          et de l’International School of Business.
        </p>
      </div>

      <div className="mt-8 grid gap-5 md:grid-cols-2">
        <section className="rounded-xl border border-line bg-surface p-6">
          <h2 className="text-lg font-semibold text-ink">
            Un assistant en démonstration
          </h2>
          <p className="mt-3 text-sm leading-6 text-muted">
            Les réponses sont produites localement à partir du catalogue mock
            du Frontend. Elles ne sont pas générées par un service distant et
            ne sont pas synchronisées avec le Backend.
          </p>
        </section>
        <section className="rounded-xl border border-line bg-surface p-6">
          <h2 className="text-lg font-semibold text-ink">
            Un historique sur votre appareil
          </h2>
          <p className="mt-3 text-sm leading-6 text-muted">
            Les conversations sont conservées dans le stockage local du
            navigateur. Elles restent privées à cet appareil et peuvent être
            supprimées depuis la barre latérale.
          </p>
        </section>
      </div>

      <Link
        href={ROUTES.newChat}
        className={buttonStyles("primary", "md", "mt-8")}
      >
        Discuter avec l’assistant
      </Link>
    </Container>
  );
}
