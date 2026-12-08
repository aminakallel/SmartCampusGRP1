# SmartCampus AI (`SmartCampusGRP1`)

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
