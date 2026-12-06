HEAD
# SmartCampus AI — Frontend

Interface d’orientation universitaire **SmartCampus AI**. L’application présente
les formations de l’**IIT** et de l’**ISB**, un assistant de démonstration, un
historique de conversations local et l’espace équipe.

> Tâche SA-8 — Initialiser le Frontend (Next.js).

## Stack

- **Next.js 16** (App Router, Turbopack)
- **React 19** + **TypeScript**
- **Tailwind CSS 4**

## Prérequis

- **Node.js 20.9 ou supérieur** — vérifier avec `node -v`
- **npm** (fourni avec Node.js)

## Installation

```bash
npm install
```

## Lancement en développement

```bash
npm run dev
```

Puis ouvrir [http://localhost:3000](http://localhost:3000) dans le navigateur.
La page se met à jour automatiquement à chaque modification.

## Configuration

L’application publique et l’assistant fonctionnent sans connexion au Backend.
Les variables API restent documentées pour une étape de raccordement ultérieure ;
elles ne sont pas utilisées par les pages publiques de cette version. Copier le
fichier d’exemple pour configurer le lien externe de préinscription, si nécessaire :

```bash
copy .env.example .env.local
```

| Variable                         | Rôle                                                                | Valeur par défaut |
| -------------------------------- | ------------------------------------------------------------------- | ----------------- |
| `NEXT_PUBLIC_API_BASE_URL`       | Réservée au futur raccordement de l’API.                            | vide              |
| `NEXT_PUBLIC_USE_MOCK_API`       | Configuration de compatibilité du service catalogue existant.      | vide              |
| `NEXT_PUBLIC_PREINSCRIPTION_URL` | Lien externe du formulaire de préinscription de la faculté.         | vide              |

> Le bouton « Se préinscrire » est masqué tant que `NEXT_PUBLIC_PREINSCRIPTION_URL`
> est vide (aucun lien mort n’est affiché).

**Fonctionnement de cette étape :** les pages publiques et l’assistant utilisent les
données locales de démonstration (`lib/mock-data.ts`). L’historique est conservé
dans le stockage local du navigateur. Les conversations ne sont pas synchronisées
avec le Backend ; aucune connexion au Backend n’est utilisée par l’interface publique.
La couche de services pourra être remplacée lors de l’étape de raccordement.

> Les variables exposées au navigateur doivent obligatoirement être préfixées par
> `NEXT_PUBLIC_`.

## Structure du projet

```
app/                         Routes et pages (App Router)
  layout.tsx                 Layout racine (navigation applicative + métadonnées)
  page.tsx                   Page d’accueil avec la photo locale du campus
  chat/                      Assistant IA pleine page
  formations/                Catalogues IIT et ISB
  conditions-admission/      Informations et liens institutionnels
  a-propos/                  Présentation de la plateforme
  dashboard/                 Espace admissions (responsables)
  not-found.tsx              Page 404
components/
  layout/                    Barre latérale et shell de l’application
  site/                      Composants communs du site
  ui/                        Composants communs (Button, Card, Badge, Container...)
  chat/                      Interface de chat et cartes de formations
  providers/                 Thème, langue et conversations locales
lib/
  config.ts                  Configuration (API, préinscription, mode mock)
  api-client.ts              Client HTTP générique vers le backend
  services/catalogue.ts      Services de consultation du catalogue
  assistant.ts               Réponses simulées du chat (mode mock)
  mock-data.ts               Données de démonstration
  conversations/             Modèle et persistance navigateur de l’historique
  services/assistant.ts      Adaptateur local de réponses (remplaçable par l’API)
  navigation.ts              Éléments de navigation
  cn.ts                      Utilitaire de classes CSS
types/                       Types métier partagés (Programme, ChatMessage...)
```

## Routes disponibles

| Route        | Description                                    |
| ------------ | ---------------------------------------------- |
| `/`                       | Accueil et présentation des établissements |
| `/chat`                   | Assistant IA et historique local          |
| `/formations/iit`         | Catalogue de l’IIT                        |
| `/formations/isb`         | Catalogue de l’ISB                        |
| `/conditions-admission`   | Informations d’admission                  |
| `/a-propos`               | À propos de SmartCampus AI                |
| `/dashboard`              | Espace admissions (responsables)          |

La préinscription n'est plus une route interne : elle pointe vers le formulaire
externe de la faculté via `NEXT_PUBLIC_PREINSCRIPTION_URL`.

## Scripts

| Commande        | Description                                  |
| --------------- | -------------------------------------------- |
| `npm run dev`   | Démarre le serveur de développement           |
| `npm run build` | Compile l'application pour la production      |
| `npm start`     | Démarre le serveur de production              |
| `npm run lint`  | Analyse statique du code (ESLint)             |

## Notes

- Les réponses de l’assistant utilisent des **données mockées** (`lib/mock-data.ts`).
  Le service API sera raccordé ultérieurement, sans changer l’interface de chat.
- Le catalogue public et l’assistant utilisent les formations de
  `lib/mock-data.ts`. Les conditions et débouchés absents des mocks sont indiqués
  comme non renseignés, plutôt que présentés comme des faits.
- L’image du campus fournie avec le projet est publiée dans
  `public/images/campus-iit-isb.webp` et affichée uniquement sur l’accueil.
- L'interface est **responsive** et prend en charge le thème clair et sombre.
