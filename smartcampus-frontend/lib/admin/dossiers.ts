import { useSyncExternalStore } from "react";
import type { BadgeTone } from "@/components/ui/badge";
import type { Etablissement } from "@/types";

export type DossierStatut =
  | "En attente"
  | "Préinscrit"
  | "Entretien planifié"
  | "Admis";

export const DOSSIER_STATUTS: DossierStatut[] = [
  "En attente",
  "Préinscrit",
  "Entretien planifié",
  "Admis",
];

export const DOSSIER_STATUT_TONE: Record<DossierStatut, BadgeTone> = {
  "En attente": "warning",
  Préinscrit: "neutral",
  "Entretien planifié": "neutral",
  Admis: "success",
};

export interface Dossier {
  id: string;
  candidat: string;
  email: string;
  etablissement: Etablissement;
  formation: string;
  statut: DossierStatut;
  misAJour: string;
}

export const INITIAL_DOSSIERS: Dossier[] = [
  {
    id: "d-001",
    candidat: "Amine Ben Salah",
    email: "amine.bensalah@example.tn",
    etablissement: "IIT",
    formation: "Cycle Préparatoire MP",
    statut: "En attente",
    misAJour: "12 nov. 2026",
  },
  {
    id: "d-002",
    candidat: "Ines Trabelsi",
    email: "ines.trabelsi@example.tn",
    etablissement: "ISB",
    formation: "Licence en Management",
    statut: "Préinscrit",
    misAJour: "11 nov. 2026",
  },
  {
    id: "d-003",
    candidat: "Youssef Khelifi",
    email: "youssef.khelifi@example.tn",
    etablissement: "IIT",
    formation: "Cycle Ingénieur Informatique",
    statut: "Entretien planifié",
    misAJour: "10 nov. 2026",
  },
  {
    id: "d-004",
    candidat: "Salma Gharbi",
    email: "salma.gharbi@example.tn",
    etablissement: "ISB",
    formation: "Cycle Ingénieur en Management",
    statut: "Admis",
    misAJour: "09 nov. 2026",
  },
  {
    id: "d-005",
    candidat: "Mehdi Bouazizi",
    email: "mehdi.bouazizi@example.tn",
    etablissement: "IIT",
    formation: "Licence en Sciences de l’Informatique",
    statut: "Préinscrit",
    misAJour: "08 nov. 2026",
  },
  {
    id: "d-006",
    candidat: "Nour Jaziri",
    email: "nour.jaziri@example.tn",
    etablissement: "ISB",
    formation: "Licence en Management",
    statut: "En attente",
    misAJour: "08 nov. 2026",
  },
  {
    id: "d-007",
    candidat: "Rania Hamdi",
    email: "rania.hamdi@example.tn",
    etablissement: "IIT",
    formation: "Cycle Ingénieur Génie Électrique",
    statut: "Entretien planifié",
    misAJour: "07 nov. 2026",
  },
  {
    id: "d-008",
    candidat: "Karim Zouari",
    email: "karim.zouari@example.tn",
    etablissement: "IIT",
    formation: "Cycle Préparatoire MP",
    statut: "Admis",
    misAJour: "05 nov. 2026",
  },
  {
    id: "d-009",
    candidat: "Emna Chaabane",
    email: "emna.chaabane@example.tn",
    etablissement: "ISB",
    formation: "Cycle Ingénieur en Management",
    statut: "Préinscrit",
    misAJour: "04 nov. 2026",
  },
  {
    id: "d-010",
    candidat: "Hedi Mansouri",
    email: "hedi.mansouri@example.tn",
    etablissement: "IIT",
    formation: "Licence en Sciences de l’Informatique",
    statut: "En attente",
    misAJour: "03 nov. 2026",
  },
];

const KEY_DOSSIERS = "smartcampus.mock.dossiers.v1";
const listeners = new Set<() => void>();
let cachedRaw: string | null | undefined;
let cachedDossiers: Dossier[] = INITIAL_DOSSIERS;

function formatToday(): string {
  return new Intl.DateTimeFormat("fr-FR", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  }).format(new Date());
}

function getSnapshot(): Dossier[] {
  try {
    const raw = localStorage.getItem(KEY_DOSSIERS);
    if (raw !== cachedRaw) {
      cachedRaw = raw;
      if (raw) {
        const parsed = JSON.parse(raw) as Dossier[];
        if (Array.isArray(parsed) && parsed.length > 0) {
          cachedDossiers = parsed;
          return cachedDossiers;
        }
      }
      cachedDossiers = INITIAL_DOSSIERS;
    }
  } catch {
    cachedDossiers = INITIAL_DOSSIERS;
  }
  return cachedDossiers;
}

function subscribe(callback: () => void) {
  listeners.add(callback);
  return () => {
    listeners.delete(callback);
  };
}

function persist(next: Dossier[]) {
  try {
    localStorage.setItem(KEY_DOSSIERS, JSON.stringify(next));
    cachedRaw = undefined;
    listeners.forEach((l) => l());
  } catch {
    /* stockage indisponible */
  }
}

export function useDossiers(): Dossier[] {
  return useSyncExternalStore(subscribe, getSnapshot, () => INITIAL_DOSSIERS);
}

export function updateDossierStatut(id: string, nextStatut: DossierStatut) {
  const next = getSnapshot().map((d) =>
    d.id === id ? { ...d, statut: nextStatut, misAJour: formatToday() } : d,
  );
  persist(next);
}

export function findDossierByEmail(
  dossiers: Dossier[],
  email: string,
): Dossier | undefined {
  const normalized = email.trim().toLowerCase();
  if (!normalized) return undefined;
  return dossiers.find((d) => d.email.trim().toLowerCase() === normalized);
}

export function submitCandidatePreinscription(input: {
  candidat: string;
  email: string;
  etablissement: Etablissement;
  formation: string;
}): { created: boolean; dossier: Dossier } {
  const current = getSnapshot();
  const existing = findDossierByEmail(current, input.email);
  if (existing) {
    return { created: false, dossier: existing };
  }
  const newDossier: Dossier = {
    id: `d-${crypto.randomUUID().slice(0, 6)}`,
    candidat: input.candidat,
    email: input.email.trim().toLowerCase(),
    etablissement: input.etablissement,
    formation: input.formation,
    statut: "Préinscrit",
    misAJour: formatToday(),
  };
  const next = [newDossier, ...current];
  persist(next);
  return { created: true, dossier: newDossier };
}

