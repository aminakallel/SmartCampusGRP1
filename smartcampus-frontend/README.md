<<<<<<< HEAD:frontend/README.md
# SmartCampus AI — Frontend

Interface de la plateforme agentique d'orientation universitaire **SmartCampus AI**.
Le site est centré sur le chat : l'accueil propose une conversation avec l'assistant
IA pour découvrir les formations de l'**IIT** et de l'**ISB**, puis se préinscrire sur
le site de la faculté. L'espace équipe (dashboard) permet de suivre les candidatures.
=======
HEAD
# SmartCampus AI — Frontend

Interface d’orientation universitaire **SmartCampus AI**. L’application présente
les formations de l’**IIT** et de l’**ISB**, un assistant de démonstration, un
historique de conversations local et l’espace équipe.
>>>>>>> origin/roua:smartcampus-frontend/README.md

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
<<<<<<< HEAD:frontend/README.md
npm ci
```

`npm ci` installs the exact versions recorded in `package-lock.json`.

=======
npm install
```

>>>>>>> origin/roua:smartcampus-frontend/README.md
## Lancement en développement

```bash
npm run dev
```

Puis ouvrir [http://localhost:3000](http://localhost:3000) dans le navigateur.
La page se met à jour automatiquement à chaque modification.

<<<<<<< HEAD:frontend/README.md
## Configuration de la connexion API

La connexion au backend est pilotée par variables d'environnement. Copier le fichier
d'exemple puis adapter si nécessaire :

Avant de créer le fichier, vérifiez que `.env.local` n'existe pas déjà afin de ne pas
écraser une configuration locale. S'il est absent, créez-le depuis Ubuntu/WSL avec :

```bash
cp .env.example .env.local
=======
## Configuration

L’application publique et l’assistant fonctionnent sans connexion au Backend.
Les variables API restent documentées pour une étape de raccordement ultérieure ;
elles ne sont pas utilisées par les pages publiques de cette version. Copier le
fichier d’exemple pour configurer le lien externe de préinscription, si nécessaire :

```bash
copy .env.example .env.local
>>>>>>> origin/roua:smartcampus-frontend/README.md
```

| Variable                         | Rôle                                                                | Valeur par défaut |
| -------------------------------- | ------------------------------------------------------------------- | ----------------- |
<<<<<<< HEAD:frontend/README.md
| `NEXT_PUBLIC_API_BASE_URL`       | URL de base du backend (ex. `http://localhost:8000`).               | vide              |
| `NEXT_PUBLIC_USE_MOCK_API`       | `"true"` pour forcer les données locales, `"false"` pour l'API.     | vide              |
| `NEXT_PUBLIC_PREINSCRIPTION_URL` | Lien externe du formulaire de préinscription de la faculté.         | exemple à confirmer |

> Le bouton « Se préinscrire » est masqué tant que `NEXT_PUBLIC_PREINSCRIPTION_URL`
> est vide (aucun lien mort n'est affiché).

**Fonctionnement du mode mock :** tant que `NEXT_PUBLIC_API_BASE_URL` est vide,
l'application fonctionne **sans backend** grâce aux données de démonstration
(`lib/mock-data.ts`). Dès que l'URL est renseignée, les services appellent l'API réelle
(actuellement `GET {API_BASE_URL}/api/catalogue/programmes`).

**Configuration CORS :** lorsque l'API réelle est activée, le Backend doit
autoriser l'origine `http://localhost:3000` dans `CORS_ORIGINS`.

**Limite d'intégration connue :** le client Frontend utilise le préfixe
`/api/catalogue`, tandis que le routeur catalogue Backend actuel est monté sous
`/api/v1/catalogue`. Le mode mock reste le mode local par défaut ; confirmez
le préfixe commun avec l'équipe avant de considérer le catalogue connecté.
Cette documentation ne modifie aucun contrat ni aucune route.

> Les variables exposées au navigateur doivent obligatoirement être préfixées par
> `NEXT_PUBLIC_`, c'est pourquoi la variable `API_BASE_URL` est nommée
> `NEXT_PUBLIC_API_BASE_URL`.
=======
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
>>>>>>> origin/roua:smartcampus-frontend/README.md

## Structure du projet

```
app/                         Routes et pages (App Router)
<<<<<<< HEAD:frontend/README.md
  layout.tsx                 Layout racine (header + footer + chat + métadonnées)
  page.tsx                   Accueil (chat ouvert automatiquement)
  dashboard/                 Espace admissions (responsables)
  not-found.tsx              Page 404
components/
  site/                      Header et footer du site
  ui/                        Composants communs (Button, Card, Badge, Container...)
  chat/                      Chat, cartes de formations
=======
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
>>>>>>> origin/roua:smartcampus-frontend/README.md
lib/
  config.ts                  Configuration (API, préinscription, mode mock)
  api-client.ts              Client HTTP générique vers le backend
  services/catalogue.ts      Services de consultation du catalogue
  assistant.ts               Réponses simulées du chat (mode mock)
  mock-data.ts               Données de démonstration
<<<<<<< HEAD:frontend/README.md
=======
  conversations/             Modèle et persistance navigateur de l’historique
  services/assistant.ts      Adaptateur local de réponses (remplaçable par l’API)
>>>>>>> origin/roua:smartcampus-frontend/README.md
  navigation.ts              Éléments de navigation
  cn.ts                      Utilitaire de classes CSS
types/                       Types métier partagés (Programme, ChatMessage...)
```

## Routes disponibles

<<<<<<< HEAD:frontend/README.md
Les comptes affichés sur la page de connexion sont fictifs et réservés à la
démonstration locale. Leurs valeurs sont visibles dans le code source : n'utilisez
aucun identifiant réel. Cette connexion de démonstration ne constitue pas une
mesure de sécurité ni une authentification côté Backend.

| Route | Description |
| --- | --- |
| `/` | Accueil — chat d'orientation (ouvert d'office) |
| `/connexion` | Connexion |
| `/dashboard` | Espace admissions (responsables) |
| `/dashboard/formations` | Gestion des formations |
| `/dashboard/journal` | Journal du dashboard |
=======
| Route        | Description                                    |
| ------------ | ---------------------------------------------- |
| `/`                       | Accueil et présentation des établissements |
| `/chat`                   | Assistant IA et historique local          |
| `/formations/iit`         | Catalogue de l’IIT                        |
| `/formations/isb`         | Catalogue de l’ISB                        |
| `/conditions-admission`   | Informations d’admission                  |
| `/a-propos`               | À propos de SmartCampus AI                |
| `/dashboard`              | Espace admissions (responsables)          |
>>>>>>> origin/roua:smartcampus-frontend/README.md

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

<<<<<<< HEAD:frontend/README.md
- Les réponses de l'assistant utilisent des **données mockées** (`lib/mock-data.ts`) :
  le modèle LLM (SA-36/SA-37), la mémoire conversationnelle (SA-26) et les API du
  catalogue (SA-21) seront connectés ultérieurement.
- Le chat remplace le catalogue : il répond avec les formations issues de
  `lib/mock-data.ts` et affiche des cartes dépliables dans le fil.
=======
- Les réponses de l’assistant utilisent des **données mockées** (`lib/mock-data.ts`).
  Le service API sera raccordé ultérieurement, sans changer l’interface de chat.
- Le catalogue public et l’assistant utilisent les formations de
  `lib/mock-data.ts`. Les conditions et débouchés absents des mocks sont indiqués
  comme non renseignés, plutôt que présentés comme des faits.
- L’image du campus fournie avec le projet est publiée dans
  `public/images/campus-iit-isb.webp` et affichée uniquement sur l’accueil.
>>>>>>> origin/roua:smartcampus-frontend/README.md
- L'interface est **responsive** et prend en charge le thème clair et sombre.
