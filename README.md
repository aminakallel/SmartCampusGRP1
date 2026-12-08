<<<<<<< HEAD
# SmartCampus AI — Frontend
=======
# SmartCampus AI (`SmartCampusGRP1`)
>>>>>>> b99924237eac6ac9d5a03c7b3c7454407f32a473

Plateforme agentique d'orientation universitaire pour l'**IIT** (Institut International de Technologie) et l'**ISB** (International School of Business) à Sfax, Tunisie.

---

## Architecture du dépôt

```text
SmartCampusGRP1/
├── smartcampus-frontend/      # Interface Next.js 16 (chat, catalogue, admissions) + Dockerfile
├── backend/                   # API FastAPI unifiée (auth JWT, sessions, catalogue, mémoire, LLM) + migrations SQL
├── agents/                    # Microservice Agents IA (:8001) + client Ollama (qwen2.5:1.5b) + benchmarks SA-32/33
├── docs/                      # Index documentaire, architecture, SA-3, SA-5, SA-13, SA-14, SA-33, SA-38 + images/
├── docker-compose.yml         # Orchestration complète (db + agents + backend + frontend)
├── .env.example               # Template global d'environnement
└── README.md
```

Pour le détail complet des flux et des couches, voir [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) et l'[index documentaire](docs/README.md).

---

## Démarrage rapide

### Option A — Stack complète via Docker Compose (recommandé en équipe)
```bash
cp .env.example .env
docker compose up --build
```
Services démarrés : `db` (PostgreSQL 16), `agents` (`:8001`), `backend` (`:8000`), `frontend` (`:3000`).

### Option B — Développement local (Windows `cmd.exe`)
1. **Ollama (`11434`) :** vérifier qu'Ollama tourne (`ollama pull qwen2.5:1.5b`).
2. **Service Agents (`8001`) :**
   ```cmd
   uvicorn agents.app:app --host 127.0.0.1 --port 8001 --reload
   ```
3. **Backend FastAPI (`8000`) :**
   ```cmd
   cd backend
   set LLM_PROVIDER=agents
   set AGENTS_BASE_URL=http://127.0.0.1:8001
   set CORS_ORIGINS=http://localhost:3000
   set AUTH_USE_IN_MEMORY=true
   set JWT_SECRET=dev-local-secret-key-minimum-32-characters
   uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
   ```
4. **Frontend Next.js (`3000`) :**
   ```cmd
   cd smartcampus-frontend
   npm run dev
   ```

---

## Vérifications & Benchmarks

<<<<<<< HEAD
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
* **Tests Backend + Agents + SA-14 + SA-38 :**
  ```cmd
  cd backend
  python -m pytest
  ```
* **Typecheck Frontend :**
  ```cmd
  cd smartcampus-frontend
  npx tsc --noEmit
  ```
* **Régénération des graphiques SA-33 :**
  ```cmd
  python agents/evaluation/generate_charts.py
  ```
>>>>>>> b99924237eac6ac9d5a03c7b3c7454407f32a473
