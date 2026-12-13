import Image from "next/image";
import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { buttonStyles } from "@/components/ui/button";
import { Container } from "@/components/ui/container";
import { Icon } from "@/components/ui/icons";
import Footer from "@/components/site/Footer";
import { PreinscriptionButton } from "@/components/auth/preinscription-button";
import { CreateAccountLink } from "@/components/auth/create-account-link";
import { MOCK_PROGRAMMES } from "@/lib/mock-data";
import { ROUTES } from "@/lib/routes";

const institutions = [
  {
    name: "IIT",
    fullName: "Institut International de Technologie",
    detail:
      "Des parcours en ingénierie, informatique, technologie et architecture à Sfax.",
    href: ROUTES.iitProgrammes,
    tone: "iit" as const,
  },
  {
    name: "ISB",
    fullName: "International School of Business",
    detail:
      "Des formations en gestion, économie, droit et administration des affaires.",
    href: ROUTES.isbProgrammes,
    tone: "isb" as const,
  },
] as const;

function ProgrammePreview({ establishment }: { establishment: "IIT" | "ISB" }) {
  const programmes = MOCK_PROGRAMMES.filter(
    (programme) => programme.etablissement === establishment,
  ).slice(0, 3);

  return (
    <div className="space-y-3">
      {programmes.map((programme) => (
        <article
          key={programme.id}
          className="rounded-xl border border-line bg-surface p-4"
        >
          <div className="flex items-start justify-between gap-3">
            <h3 className="text-sm font-semibold leading-6 text-ink">
              {programme.nom}
            </h3>
            <Badge tone={establishment === "IIT" ? "iit" : "isb"}>
              {programme.niveau}
            </Badge>
          </div>
          <p className="mt-1 text-sm leading-6 text-muted">
            {programme.description}
          </p>
        </article>
      ))}
    </div>
  );
}

export default function HomeContent() {
  return (
    <>
      <div>
        <section className="bg-paper">
          <Container className="grid gap-10 py-12 md:grid-cols-[1fr_1.05fr] md:items-center md:py-16">
            <div className="max-w-xl">
              <Badge tone="neutral">IIT · ISB · Sfax</Badge>
              <h1 className="mt-5 text-4xl font-semibold leading-tight tracking-tight text-ink md:text-5xl">
                Bienvenue sur SmartCampus AI
              </h1>
              <p className="mt-5 text-base leading-7 text-muted md:text-lg">
                Découvrez les formations de l’IIT et de l’ISB, explorez vos
                possibilités et préparez votre orientation avec un assistant
                universitaire.
              </p>
              <div className="mt-7 flex flex-wrap gap-3">
                <Link
                  href={ROUTES.newChat}
                  className={buttonStyles("primary", "md")}
                >
                  <Icon name="message" size={18} />
                  Discuter avec l’assistant
                </Link>
                <Link
                  href={ROUTES.iitProgrammes}
                  className={buttonStyles("secondary", "md")}
                >
                  Explorer les formations
                </Link>
                <CreateAccountLink size="md" />
                <PreinscriptionButton />
              </div>
              <p className="mt-4 text-xs leading-5 text-muted">
                L’assistant utilise des données locales de démonstration. Vos
                échanges ne sont pas synchronisés avec le Backend.
              </p>
            </div>

            <figure className="overflow-hidden rounded-2xl border border-line bg-surface">
              <Image
                src="/images/campus-iit-isb.webp"
                alt="Vue du campus de l’IIT et de l’ISB à Sfax"
                width={640}
                height={288}
                priority
                className="aspect-[16/9] w-full object-cover"
                sizes="(max-width: 768px) 100vw, 52vw"
              />
              <figcaption className="px-4 py-3 text-sm text-muted">
                Le campus de l’IIT et de l’ISB à Sfax
              </figcaption>
            </figure>
          </Container>
        </section>

        <section aria-labelledby="institutions-title" className="bg-surface">
          <Container className="py-14 md:py-16">
            <div className="max-w-2xl">
              <h2
                id="institutions-title"
                className="text-2xl font-semibold tracking-tight text-ink md:text-3xl"
              >
                Deux établissements, plusieurs parcours
              </h2>
              <p className="mt-3 leading-7 text-muted">
                Comparez les domaines de formation et accédez au catalogue
                correspondant à votre projet.
              </p>
            </div>
            <div className="mt-8 grid gap-5 md:grid-cols-2">
              {institutions.map((institution) => (
                <article
                  key={institution.name}
                  className="rounded-xl border border-line bg-surface p-6"
                >
                  <Badge tone={institution.tone}>{institution.name}</Badge>
                  <h3 className="mt-4 text-lg font-semibold text-ink">
                    {institution.fullName}
                  </h3>
                  <p className="mt-2 leading-6 text-muted">
                    {institution.detail}
                  </p>
                  <Link
                    href={institution.href}
                    className={buttonStyles(
                      "secondary",
                      "sm",
                      "mt-5 w-full sm:w-auto",
                    )}
                  >
                    Voir les formations
                    <Icon name="arrow-right" size={16} />
                  </Link>
                </article>
              ))}
            </div>
          </Container>
        </section>

        <section aria-labelledby="programmes-title" className="bg-paper">
          <Container className="py-14 md:py-16">
            <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
              <div className="max-w-2xl">
                <h2
                  id="programmes-title"
                  className="text-2xl font-semibold tracking-tight text-ink md:text-3xl"
                >
                  Un aperçu des formations
                </h2>
                <p className="mt-3 leading-7 text-muted">
                  Sélection issue du catalogue local. Les fiches détaillées
                  restent disponibles auprès des établissements.
                </p>
              </div>
              <Link
                href={ROUTES.newChat}
                className={buttonStyles("ghost", "sm", "shrink-0")}
              >
                Demander conseil
                <Icon name="arrow-right" size={16} />
              </Link>
            </div>
            <div className="mt-8 grid gap-8 lg:grid-cols-2">
              {institutions.map((institution) => (
                <section key={institution.name} aria-label={`Formations ${institution.name}`}>
                  <div className="mb-3 flex items-center justify-between">
                    <h3 className="font-semibold text-ink">
                      Formations {institution.name}
                    </h3>
                    <Link
                      href={institution.href}
                      className="text-sm font-medium text-iit hover:underline"
                    >
                      Tout le catalogue
                    </Link>
                  </div>
                  <ProgrammePreview establishment={institution.name} />
                </section>
              ))}
            </div>
          </Container>
        </section>

        <section
          aria-labelledby="admission-title"
          className="border-y border-line bg-surface"
        >
          <Container className="grid gap-8 py-14 md:grid-cols-2 md:items-start md:py-16">
            <div>
              <h2
                id="admission-title"
                className="text-2xl font-semibold tracking-tight text-ink md:text-3xl"
              >
                Conditions d’admission
              </h2>
              <p className="mt-3 leading-7 text-muted">
                Les prérequis officiels ne sont pas encore renseignés dans le
                catalogue local. Consultez les établissements pour vérifier les
                conditions en vigueur.
              </p>
              <Link
                href={ROUTES.admissions}
                className={buttonStyles("secondary", "sm", "mt-5")}
              >
                Consulter les informations
              </Link>
            </div>
            <div>
              <h2 className="text-2xl font-semibold tracking-tight text-ink md:text-3xl">
                Débouchés professionnels
              </h2>
              <p className="mt-3 leading-7 text-muted">
                Les débouchés varient selon le cursus. Le catalogue de
                démonstration ne contient pas encore de données détaillées sur
                les métiers après chaque formation.
              </p>
              <Link
                href={ROUTES.newChat}
                className={buttonStyles("ghost", "sm", "mt-5")}
              >
                Poser une question à l’assistant
                <Icon name="arrow-right" size={16} />
              </Link>
            </div>
          </Container>
        </section>

        <section className="bg-iit text-primary-foreground">
          <Container className="flex flex-col items-start justify-between gap-5 py-10 sm:flex-row sm:items-center">
            <div>
              <h2 className="text-xl font-semibold">
                Votre projet mérite un échange.
              </h2>
              <p className="mt-1 text-sm text-primary-foreground/80">
                Posez une question sur les formations de l’IIT et de l’ISB.
              </p>
            </div>
            <Link
              href={ROUTES.newChat}
              className={buttonStyles(
                "secondary",
                "md",
                "border-white bg-white text-iit hover:bg-white/90",
              )}
            >
              Parler à l’assistant
              <Icon name="arrow-right" size={17} />
            </Link>
          </Container>
        </section>
      </div>
      <Footer />
    </>
  );
}
