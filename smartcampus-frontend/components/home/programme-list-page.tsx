import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { buttonStyles } from "@/components/ui/button";
import { Container } from "@/components/ui/container";
import { MOCK_PROGRAMMES } from "@/lib/mock-data";
import { ROUTES } from "@/lib/routes";
import type { Etablissement } from "@/types";

const institutionDetails: Record<Etablissement, string> = {
  IIT: "Institut International de Technologie",
  ISB: "International School of Business",
};

export default function ProgrammeListPage({
  establishment,
}: {
  establishment: Etablissement;
}) {
  const programmes = MOCK_PROGRAMMES.filter(
    (programme) => programme.etablissement === establishment,
  );
  const tone = establishment === "IIT" ? "iit" : "isb";

  return (
    <Container className="py-10 sm:py-14">
      <header className="max-w-3xl">
        <Badge tone={tone}>{establishment}</Badge>
        <h1 className="mt-4 text-3xl font-semibold tracking-tight text-ink sm:text-4xl">
          Formations de {institutionDetails[establishment]}
        </h1>
        <p className="mt-3 leading-7 text-muted">
          Catalogue local de démonstration. Les conditions d’accès, durées et
          débouchés doivent être confirmés auprès de l’établissement.
        </p>
        <p className="mt-2 text-xs text-muted">
          {programmes.length} formations répertoriées · Données non synchronisées
          avec le Backend
        </p>
      </header>

      <div className="mt-8 grid gap-4 md:grid-cols-2">
        {programmes.map((programme) => (
          <article
            key={programme.id}
            className="flex h-full flex-col rounded-xl border border-line bg-surface p-5"
          >
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={tone}>{programme.niveau}</Badge>
              {programme.duree !== "À renseigner" ? (
                <span className="text-xs text-muted">
                  Durée : {programme.duree}
                </span>
              ) : null}
            </div>
            <h2 className="mt-4 text-lg font-semibold leading-7 text-ink">
              {programme.nom}
            </h2>
            <p className="mt-2 flex-1 text-sm leading-6 text-muted">
              {programme.description}
            </p>
            <div className="mt-5 flex flex-wrap gap-3 border-t border-line pt-4">
              {programme.lien ? (
                <a
                  href={programme.lien}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex min-h-11 items-center gap-2 text-sm font-medium text-iit hover:underline"
                >
                  Visiter le site officiel
                  <span className="sr-only">(s’ouvre dans un nouvel onglet)</span>
                </a>
              ) : (
                <span className="inline-flex min-h-11 items-center text-sm text-muted">
                  Informations complémentaires à confirmer
                </span>
              )}
            </div>
          </article>
        ))}
      </div>

      <div className="mt-10 rounded-xl border border-line bg-surface p-5 sm:flex sm:items-center sm:justify-between sm:gap-6">
        <p className="max-w-2xl text-sm leading-6 text-muted">
          Besoin d’aide pour comparer ces parcours ? L’assistant répond à partir
          des mêmes données locales de démonstration.
        </p>
        <Link
          href={ROUTES.newChat}
          className={buttonStyles("primary", "sm", "mt-4 shrink-0 sm:mt-0")}
        >
          Parler à l’assistant
        </Link>
      </div>
    </Container>
  );
}
