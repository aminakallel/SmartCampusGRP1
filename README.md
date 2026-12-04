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
