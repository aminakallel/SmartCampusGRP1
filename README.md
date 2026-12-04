<<<<<<< HEAD
HEAD
# SmartCampus AI — Frontend

Interface de la plateforme agentique d'orientation universitaire **SmartCampus AI**.
Le site est centré sur le chat : l'accueil propose une conversation avec l'assistant
IA pour découvrir les formations de l'**IIT** et de l'**ISB**, puis se préinscrire sur
le site de la faculté. L'espace équipe (dashboard) permet de suivre les candidatures.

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

## Configuration de la connexion API

La connexion au backend est pilotée par variables d'environnement. Copier le fichier
d'exemple puis adapter si nécessaire :

```bash
copy .env.example .env.local
```

| Variable                         | Rôle                                                                | Valeur par défaut |
| -------------------------------- | ------------------------------------------------------------------- | ----------------- |
| `NEXT_PUBLIC_API_BASE_URL`       | URL de base du backend (ex. `http://localhost:8000`).               | vide              |
| `NEXT_PUBLIC_USE_MOCK_API`       | `"true"` pour forcer les données locales, `"false"` pour l'API.     | vide              |
| `NEXT_PUBLIC_PREINSCRIPTION_URL` | Lien externe du formulaire de préinscription de la faculté.         | vide              |

> Le bouton « Se préinscrire » est masqué tant que `NEXT_PUBLIC_PREINSCRIPTION_URL`
> est vide (aucun lien mort n'est affiché).

**Fonctionnement du mode mock :** tant que `NEXT_PUBLIC_API_BASE_URL` est vide,
l'application fonctionne **sans backend** grâce aux données de démonstration
(`lib/mock-data.ts`). Dès que l'URL est renseignée, les services appellent l'API réelle
(par exemple `GET {API_BASE_URL}/api/catalogue/programmes`).

> Les variables exposées au navigateur doivent obligatoirement être préfixées par
> `NEXT_PUBLIC_`, c'est pourquoi la variable `API_BASE_URL` est nommée
> `NEXT_PUBLIC_API_BASE_URL`.

## Structure du projet

```
app/                         Routes et pages (App Router)
  layout.tsx                 Layout racine (header + footer + chat + métadonnées)
  page.tsx                   Accueil (chat ouvert automatiquement)
  dashboard/                 Espace admissions (responsables)
  not-found.tsx              Page 404
components/
  site/                      Header et footer du site
  ui/                        Composants communs (Button, Card, Badge, Container...)
  chat/                      Chat, cartes de formations
lib/
  config.ts                  Configuration (API, préinscription, mode mock)
  api-client.ts              Client HTTP générique vers le backend
  services/catalogue.ts      Services de consultation du catalogue
  assistant.ts               Réponses simulées du chat (mode mock)
  mock-data.ts               Données de démonstration
  navigation.ts              Éléments de navigation
  cn.ts                      Utilitaire de classes CSS
types/                       Types métier partagés (Programme, ChatMessage...)
```

## Routes disponibles

| Route        | Description                                    |
| ------------ | ---------------------------------------------- |
| `/`          | Accueil — chat d'orientation (ouvert d'office) |
| `/dashboard` | Espace admissions (responsables)               |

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

- Les réponses de l'assistant utilisent des **données mockées** (`lib/mock-data.ts`) :
  le modèle LLM (SA-36/SA-37), la mémoire conversationnelle (SA-26) et les API du
  catalogue (SA-21) seront connectés ultérieurement.
- Le chat remplace le catalogue : il répond avec les formations issues de
  `lib/mock-data.ts` et affiche des cartes dépliables dans le fil.
- L'interface est **responsive** et prend en charge le thème clair et sombre.
=======
"# SmartCampusGRP1" 
origin/roua
=======
# SmartCampus AI

SmartCampus AI is a university-orientation project for the IIT and ISB. The
repository contains a Next.js frontend and a FastAPI backend with PostgreSQL
infrastructure for local development.

## Local development

### Prerequisites

- Docker Desktop with Docker Compose v2 (or Docker Engine and Compose).
- Node.js 20.9 or newer and npm.
- Git.

The Frontend runs directly on the host. Compose starts only PostgreSQL and the
Backend; it does not define a Frontend container.

### 1. Configure and start PostgreSQL and the Backend

From the repository root, open a terminal in `backend/`. Create the local
environment file only if it does not already exist, then replace the
development password placeholder privately. Never commit `.env`.

PowerShell:

```powershell
cd backend
if (!(Test-Path .env)) { Copy-Item .env.example .env }
docker compose up -d --build db backend
docker compose ps
```

WSL/Linux:

```bash
cd backend
[ -f .env ] || cp .env.example .env
docker compose up -d --build db backend
docker compose ps
```

Wait until PostgreSQL reports `healthy`. The Backend health status may take a
few seconds to follow. The Compose project uses the persistent volume key
`postgres_data` (currently named `backend_postgres_data` for this project).
Normal starts and `docker compose stop` preserve it. **Do not use
`docker compose down -v`**; that removes the volume and its database files.

To start already-created containers without rebuilding, start PostgreSQL first,
wait for its healthcheck, and then start the Backend:

```bash
cd backend
docker compose start db
docker compose ps db
docker compose start backend
docker compose ps
```

### 2. Start the Frontend

Open a second terminal at the repository root:

```bash
cd frontend
npm ci
# Optional: create .env.local from the example if you need to configure the API.
npm run dev
```

The default empty API base URL keeps the Frontend in local demonstration/mock
mode. Preserve an existing `.env.local`; do not commit it.

### Local URLs

| Service | URL |
| --- | --- |
| Frontend | [http://localhost:3000](http://localhost:3000) |
| Backend health | [http://localhost:8000/health](http://localhost:8000/health) |
| Database health | [http://localhost:8000/health/db](http://localhost:8000/health/db) |
| Swagger UI | [http://localhost:8000/docs](http://localhost:8000/docs) |
| PostgreSQL from the host | `127.0.0.1:55432` |

PostgreSQL listens on port 5432 inside Compose and is published only on the
host loopback address at port 55432. The Backend container connects to
`db:5432`; host-run tools use `127.0.0.1:55432`. Port 5432 on the host is
reserved for the separate Odoo installation.

### Environment variables

Use the examples as templates; they contain development placeholders, not
credentials for deployment. Configure values in local `backend/.env` and,
when needed, `frontend/.env.local`. Do not paste real credentials into
documentation or commit them.

| File | Variable | Purpose |
| --- | --- | --- |
| `backend/.env.example` | `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Local PostgreSQL database and role. Replace the password placeholder privately. |
| `backend/.env.example` | `DATABASE_URL` | Host-side SQLAlchemy URL; the Compose Backend uses the internal `db:5432` address. |
| `backend/.env.example` | `APP_NAME`, `APP_VERSION`, `ENVIRONMENT`, `LOG_LEVEL` | Backend application metadata and logging. |
| `backend/.env.example` | `CORS_ORIGINS` | Explicit browser origins; use `http://localhost:3000` for local Frontend access. |
| `frontend/.env.example` | `NEXT_PUBLIC_API_BASE_URL` | Backend base URL, normally `http://localhost:8000` when enabling live API calls. |
| `frontend/.env.example` | `NEXT_PUBLIC_USE_MOCK_API` | Forces local mock data when set to `true`. |
| `frontend/.env.example` | `NEXT_PUBLIC_PREINSCRIPTION_URL` | External registration link; confirm the intended official URL before use. |

#### Frontend/API integration note

The Frontend defaults to mock data and runs without a Backend URL. The current
catalogue client requests `/api/catalogue/programmes`, while the Backend
catalogue router is mounted under `/api/v1/catalogue`. This route-prefix
difference still requires team confirmation; this guide does not change either
API contract. Do not treat the default mock demonstration as a live catalogue
integration.

### Health and documentation checks

```bash
curl -i http://localhost:8000/health
curl -i http://localhost:8000/health/db
```

Open Swagger at `http://localhost:8000/docs`. The API health endpoint checks
the Backend process; the database health endpoint checks PostgreSQL
connectivity. No migration or seed is run automatically by the startup
commands above.

## Project guides

- [Backend setup and QA](backend/README.md)
- [Frontend setup](frontend/README.md)
- [Backend QA report](backend/QA_REPORT.md)
>>>>>>> origin/yasmin
