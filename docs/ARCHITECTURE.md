# SmartCampus AI — Architecture Technique Globale

Ce document décrit l'architecture complète et câblée du dépôt **SmartCampusGRP1** (Frontend Next.js, Backend FastAPI unifié, Service Agents IA, Ollama local `qwen2.5:1.5b` et PostgreSQL).

---

## 1. Vue d'Ensemble (Diagramme de Flux)

```mermaid
flowchart LR
    User["Visiteur / Candidat / Admin"] -->|"HTTP / Next.js :3000"| FE["Frontend Next.js\n(smartcampus-frontend/)"]
    FE -->|"GET /api/v1/catalogue/programmes\nPOST /api/v1/sessions/visiteur\nPOST /api/v1/conversation/message"| BE["Backend FastAPI\n(backend/app/main.py :8000)"]

    BE -->|"SQLAlchemy / psycopg"| DB[("PostgreSQL 16\n(port 55432 local / db:5432 Compose)")]
    BE -->|"LLM_PROVIDER=agents\nPOST /agent/chat"| AG["Service Agents IA\n(agents/app.py :8001)"]
    BE -->|"LLM_PROVIDER=ollama\nPOST /api/chat"| OL["Ollama Local\n(qwen2.5:1.5b :11434)"]
    AG -->|"POST /api/chat"| OL
```

---

## 2. Organisation des Couches du Dépôt

| Couche | Emplacement | Rôle & Responsabilités |
| :--- | :--- | :--- |
| **Frontend** | [`smartcampus-frontend/`](../smartcampus-frontend/) | Interface Next.js 16 (accueil, `/chat`, catalogue IIT/ISB, espace admissions). Bascule proprement entre le mode mock (`NEXT_PUBLIC_USE_MOCK_API`) et l'API FastAPI réelle (`NEXT_PUBLIC_API_BASE_URL`). |
| **Backend API** | [`backend/app/`](../backend/app/) | Point d'entrée unifié [`main.py`](../backend/app/main.py) : santé, authentification JWT (`SA-28`), sessions visiteur (`SA-25`), rattachement (`SA-29`), mémoire temporaire (`SA-26`), catalogue public/admin (`SA-20`, `SA-21`, `SA-22`), orchestration conversationnelle et abstraction LLM (`SA-36`). |
| **Service Agents IA** | [`agents/`](../agents/) | Microservice FastAPI ([`app.py`](../agents/app.py)), orchestration des prompts ([`prompts.py`](../agents/prompts.py), [`service.py`](../agents/service.py)), client Ollama sync/async ([`client.py`](../agents/client.py)), configuration ([`llm_config.py`](../agents/llm_config.py)) et suite de benchmark SA-32/SA-33 ([`evaluation/`](../agents/evaluation/)). |
| **Base de données** | [`backend/migrations/`](../backend/migrations/) | Schémas SQL PostgreSQL (`utilisateur`, `etablissements`, `formations_parcours`, `criteres_admission`, `tarifs`) et scripts de seed idempotents (`backend/scripts/`). |
| **Documentation** | [`docs/`](../docs/) | Contrat API & RBAC ([`SA-5_contrat_api.md`](SA-5_contrat_api.md)), modèle de données ([`SA-14_modele_donnees.md`](SA-14_modele_donnees.md)), benchmark LLM ([`SA-33_rapport_comparaison_llm.md`](SA-33_rapport_comparaison_llm.md)) et cahier de recette QA ([`SA-38_rapport_qa_dialogue.md`](SA-38_rapport_qa_dialogue.md)). |

---

## 3. Architecture Interne du Backend (`backend/app/`)

```text
backend/app/
├── main.py                      # Assemblage des routers, CORS (X-Session-ID, Authorization), enveloppe SA-5
├── core/
│   ├── config.py                # Settings Pydantic (postgresql / postgresql+psycopg, protection port 5432 Odoo, LLM_PROVIDER)
│   ├── errors.py                # AppError + formatage validation
│   └── security.py              # Dépendances temporaires X-Role pour SA-20
├── db/database.py               # Engine SQLAlchemy, SessionLocal, get_db
├── auth/                        # SA-28 : /api/v1/auth/{register,login,me}, JWT HS256, PostgresUserRepository
├── api/
│   ├── routes/
│   │   ├── health.py            # /health, /health/db
│   │   ├── guest_sessions.py    # SA-25 : /api/v1/sessions/visiteur (UUID v4 + TTL)
│   │   └── conversation_attachment.py  # SA-29 : /api/v1/chat/rattacher
│   └── v1/
│       ├── formations.py        # SA-20 : /api/v1/formations, /api/v1/criteres
│       └── etablissements.py    # /api/v1/etablissements
├── catalogue_consultation/      # SA-21 : /api/v1/catalogue/programmes (JSON mock ou PostgreSQL)
├── conversation_memory/         # SA-26 : /api/v1/memory/sessions/{session_id}
├── conversation/                # SA-36/37 : /api/v1/conversation/message (mémoire + prompt + LLM)
└── llm/
    ├── providers.py             # Interface abstraite LLMProvider
    ├── mock_provider.py         # MockLLMProvider (tests / dev sans LLM)
    ├── agents_provider.py       # AgentsServiceProvider -> http://agents:8001/agent/chat
    ├── ollama_provider.py       # OllamaLLMProvider -> http://127.0.0.1:11434/api/chat
    ├── service.py               # Timeout (504 LLM_TIMEOUT) et erreurs provider (502 LLM_PROVIDER_ERROR)
    └── router.py                # /api/v1/llm/generate + factory get_llm_service()
```

### Modes d'exécution LLM configurables (`LLM_PROVIDER`)
* `mock` *(défaut pour tests)* : réponses déterministes sans dépendance externe.
* `agents` *(recommandé en architecture distribuée / Docker)* : le Backend appelle le microservice `agents` (`AGENTS_BASE_URL=http://agents:8001`), qui gère le *System Prompt* IIT/ISB, le parsing d'historique multi-tour et l'appel à Ollama.
* `ollama` *(mode direct simplifié)* : le Backend appelle directement Ollama (`OLLAMA_BASE_URL=http://127.0.0.1:11434`, `OLLAMA_MODEL=qwen2.5:1.5b`).

---

## 4. Parcours Conversationnel & Gestion des Sessions (`SA-25` → `SA-26` → `SA-29` → `SA-36`)

```mermaid
sequenceDiagram
    participant U as Navigateur (ChatWidget)
    participant B as Backend FastAPI
    participant M as TemporaryMemoryService
    participant A as Service Agents (:8001)
    participant O as Ollama (qwen2.5:1.5b)

    U->>B: POST /api/v1/sessions/visiteur
    B->>M: create_session(session_id UUID v4, conv_*, expires_at)
    B-->>U: 201 { session_id, conversation_id }

    U->>B: POST /api/v1/conversation/message { session_id, message }
    B->>M: get_memory(session_id)
    B->>A: POST /agent/chat { prompt (historique + question) }
    A->>O: POST /api/chat (system prompt IIT/ISB + turns)
    O-->>A: Réponse générée
    A-->>B: { response, model }
    B->>M: add_message(user) + add_message(assistant)
    B-->>U: 200 { session_id, response }

    Note over U,B: Lors de l'inscription / connexion (SA-28 + SA-29)
    U->>B: POST /api/v1/auth/register { ..., session_id }
    B->>M: attach_account(session_id, user.id)
```

---

## 5. Sécurité & Garde-fous Transverses

1. **Isolation PostgreSQL Odoo vs SmartCampus :** `Settings.validate_database_url` bloque tout ciblage local du port `5432` (réservé à Odoo) et impose un port dédié (`55432` en local, `db:5432` sur le réseau interne Docker).
2. **Enveloppe d'erreur uniforme (`SA-5`) & Traçabilité :** Toutes les erreurs (`AppError`, `HTTPException`, `RequestValidationError`, `500`) suivent le format `{"error": {"code", "message", "details"}}` sans fuite de secrets ni de mots de passe ; chaque réponse porte les en-têtes `X-Request-ID` et `X-Process-Time-Ms`.
3. **Verrouillage RBAC en production :** Le header temporaire `X-Role` (`SA-20`) est automatiquement rejeté (`403 FORBIDDEN`) lorsque `ENVIRONMENT=production`, imposant l'authentification JWT (`SA-28`).
4. **Human-in-the-loop :** Aucune route LLM ou Agent ne valide d'admission officielle ni n'envoie de créneau sans validation administrateur (`SA-5`, `SA-14`).
5. **Conteneurs durcis :** `backend/Dockerfile`, `agents/Dockerfile` et `smartcampus-frontend/Dockerfile` s'exécutent tous sous des utilisateurs non privilégiés (`app` / `nextjs`) et sont orchestrés par le [`docker-compose.yml`](../docker-compose.yml) racine.
