import type { Metadata } from "next";
import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { buttonStyles } from "@/components/ui/button";
import { Container } from "@/components/ui/container";
import { ROUTES } from "@/lib/routes";

export const metadata: Metadata = {
  title: "Conditions d’admission",
  description:
    "Informations sur les admissions à l’IIT et à l’ISB et liens vers les sites officiels.",
};

const officialSites = [
  {
    name: "Institut International de Technologie",
    acronym: "IIT",
    href: "https://iit.tn/",
    tone: "iit" as const,
  },
  {
    name: "International School of Business",
    acronym: "ISB",
    href: "https://isb.tn/",
    tone: "isb" as const,
  },
];

export default function AdmissionsPage() {
  return (
    <Container className="py-10 sm:py-14">
      <div className="max-w-3xl">
        <Badge tone="neutral">Informations à vérifier auprès des écoles</Badge>
        <h1 className="mt-4 text-3xl font-semibold tracking-tight text-ink sm:text-4xl">
          Conditions d’admission
        </h1>
        <p className="mt-4 leading-7 text-muted">
          Le catalogue local de démonstration ne contient pas encore les
          prérequis officiels des formations. Pour éviter de vous communiquer
          des informations incomplètes, consultez les sites des établissements
          ou contactez directement leurs équipes.
        </p>
      </div>

      <div className="mt-8 grid gap-4 sm:grid-cols-2">
        {officialSites.map((school) => (
          <article
            key={school.acronym}
            className="rounded-xl border border-line bg-surface p-6"
          >
            <Badge tone={school.tone}>{school.acronym}</Badge>
            <h2 className="mt-4 text-lg font-semibold text-ink">
              {school.name}
            </h2>
            <a
              href={school.href}
              target="_blank"
              rel="noopener noreferrer"
              className={buttonStyles("secondary", "sm", "mt-5")}
            >
              Consulter le site officiel
              <span className="sr-only">(s’ouvre dans un nouvel onglet)</span>
            </a>
          </article>
        ))}
      </div>

      <div className="mt-8 rounded-xl border border-line bg-surface p-6">
        <h2 className="text-lg font-semibold text-ink">
          Les conversations sont locales
        </h2>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-muted">
          Les réponses de l’assistant sont générées à partir de données de
          démonstration enregistrées dans le Frontend. Elles ne constituent pas
          une confirmation d’admission et ne sont pas synchronisées avec le
          Backend.
        </p>
        <Link
          href={ROUTES.newChat}
          className={buttonStyles("primary", "sm", "mt-5")}
        >
          Poser une question à l’assistant
        </Link>
      </div>
    </Container>
  );
}
