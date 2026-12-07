# SmartCampus AI Backend

FastAPI services for health checks, catalogue management and consultation, temporary conversation memory, and LLM-backed conversation.

## Local development

Requires Python 3.12+.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

Swagger is available at `http://localhost:8000/docs`. `GET /health` checks the API; `GET /health/db` checks PostgreSQL connectivity and returns HTTP 503 when the database is unavailable.

## Docker Compose

Create `.env` from `.env.example` only if it does not already exist, and replace the local development password before starting:

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
docker compose up -d --build
```

Compose starts PostgreSQL and the API in development mode. The automatically loaded `docker-compose.override.yml` mounts `app/` into the backend container and enables Uvicorn reload, so backend code changes take effect without rebuilding or restarting the container. Start the stack again later with `docker compose up -d` (no `--build`). The development override is not for production; production deployments should use an explicit production Compose configuration.

When `AUTH_USER_STORE=memory` is selected, the development override stores its
user file in a Docker volume mounted at the container user's writable home
directory. The volume survives backend rebuilds.

`docker compose down` preserves the database volume; do not use `docker compose down -v` unless you intend to delete its data. For host-run development, start the isolated SmartCampus cluster with `.\scripts\start_smartcampus_postgres.ps1`; do not run `initdb` against an existing cluster.

## API routes

| Method | Route | Description |
|---|---|---|
| GET | `/health`, `/health/db` | API and database health |
| GET, POST, PATCH, DELETE | `/api/v1/formations` and related routes | Catalogue management (SA-20) |
| GET | `/api/v1/etablissements` | List establishments |
| GET | `/api/catalogue/programmes` | Public catalogue consultation |
| POST, GET, PATCH, DELETE | `/api/v1/memory/sessions/...` | Temporary conversation memory |
| POST | `/api/v1/llm/generate` | LLM response |
| POST | `/api/v1/conversation/message` | Conversation message |
| POST | `/api/v1/auth/register` | Create a candidate account |
| POST | `/api/v1/auth/login` | Sign in and receive a Bearer token |
| GET | `/api/v1/auth/me` | Current authenticated account |
| POST | `/api/v1/auth/change-password` | Change the authenticated account's password |
| GET | `/api/v1/auth/admin/overview`, `/api/v1/auth/admin/users` | Admin-only account overview |

Catalogue management writes require `X-Role: admin`. The management repository is in memory; its data resets when the process restarts. Public visibility is limited to published programmes.

## Candidate and administrator accounts

Public registration creates candidate accounts only. A partial unique database
index allows at most one administrator. For the local Docker database, apply the authentication and password-reset
migrations after starting the services:

```powershell
Get-Content .\migrations\0006_sa28_utilisateur.sql -Raw | docker compose exec -T db psql -U smartcampus -d smartcampus
Get-Content .\migrations\0007_password_reset_tokens.sql -Raw | docker compose exec -T db psql -U smartcampus -d smartcampus
```

Create the administrator interactively; the password is requested securely and
is not included in the command line:

```powershell
docker compose exec backend python -m scripts.provision_admin
```

## Password recovery by e-mail

Configure `FRONTEND_BASE_URL`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`,
`SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, and `SMTP_USE_TLS` in the backend environment.
Keep SMTP credentials out of source control. Apply
`migrations/0007_password_reset_tokens.sql` after `0006_sa28_utilisateur.sql`.
Reset links expire after `PASSWORD_RESET_EXPIRE_MINUTES` (30 by default) and can
only be used once. In development, when SMTP is not configured, the frontend
shows a local reset link instead.

In production, set `JWT_SECRET_KEY` to a private value of at least 32 characters.
The development Compose override supplies a stable local-only fallback key so
tokens survive automatic code reloads. For host-run development, an ephemeral
key is generated when it is unset, so tokens become invalid after a backend restart.

## Tests and demo data

Run `python -m pytest` from this directory. Unit tests use in-memory repositories and mocks. The demo seed writes only to the isolated `smartcampus_demo.seed_records` schema and is safe to rerun.
