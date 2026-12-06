export interface NavItem {
  label: string;
  href: string;
  description: string;
}

export const NAV_ITEMS: NavItem[] = [
  {
    label: "Accueil",
    href: "/",
    description: "Découvrir SmartCampus AI",
  },
  {
    label: "Assistant IA",
    href: "/chat",
    description: "Discuter avec l’assistant",
  },
  {
    label: "Formations IIT",
    href: "/formations/iit",
    description: "Formations de l’IIT",
  },
  {
    label: "Formations ISB",
    href: "/formations/isb",
    description: "Formations de l’ISB",
  },
  {
    label: "Conditions d’admission",
    href: "/conditions-admission",
    description: "Informations sur les admissions",
  },
  {
    label: "À propos",
    href: "/a-propos",
    description: "À propos de la plateforme",
  },
];
