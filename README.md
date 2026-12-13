# SmartCampus AI — SmartCampusGRP1

Plateforme d’orientation universitaire pour l’Institut International de Technologie (IIT) et l’International School of Business (ISB), à Sfax, en Tunisie.

## Architecture du dépôt

~~~text
SmartCampusGRP1/
├── smartcampus-frontend/  # Interface Next.js : catalogue, assistant et espaces utilisateur
├── backend/               # API FastAPI, authentification, catalogue, conversations et migrations
├── agents/                # Service Agents IA et outils d’évaluation
├── docs/                  # Architecture, contrats, modèles de données et rapports QA
├── docker-compose.yml     # Services PostgreSQL, Agents, Backend et Frontend
└── .env.example           # Modèle de configuration Docker Compose
~~~

Pour les flux et composants, voir [l’architecture](docs/ARCHITECTURE.md) et [l’index documentaire](docs/README.md).

## Démarrage local avec Docker Compose

Depuis la racine du dépôt, créez .env uniquement s’il n’existe pas déjà, puis renseignez des valeurs adaptées à votre environnement :

~~~bash
if [ ! -e .env ]; then cp .env.example .env; fi
~~~

Les valeurs d’exemple sont destinées au développement local. Remplacez les valeurs de démonstration, notamment les secrets, avant tout partage ou déploiement. Ne publiez jamais le fichier .env.

Démarrez la stack :

~~~bash
docker compose up --build
~~~

Compose déclare PostgreSQL, le service Agents, FastAPI et Next.js. Les ports applicatifs sont 8001, 8000 et 3000 respectivement. PostgreSQL reste sur le réseau Compose et n’a pas de port hôte publié par la configuration racine.

- Frontend : http://localhost:3000
- Backend : http://localhost:8000
- Swagger : http://localhost:8000/docs
- Agents : http://localhost:8001

Arrêt sans suppression des données :

~~~bash
docker compose down
~~~

Ne supprimez pas le volume PostgreSQL avec une commande de suppression de volumes.

## Démarrage local séparé

Le service Agents est optionnel lorsque le Backend utilise son fournisseur local Ollama. Pour exécuter les services séparément, ouvrez des terminaux distincts depuis la racine du dépôt.

1. Si le fournisseur choisi utilise Ollama, démarrez Ollama et installez le modèle configuré.
2. Pour le service Agents :

   ~~~cmd
   uvicorn agents.app:app --host 127.0.0.1 --port 8001 --reload
   ~~~

3. Pour le Backend, configurez d’abord backend/.env à partir de backend/.env.example, puis lancez :

   ~~~cmd
   cd backend
   set LLM_PROVIDER=agents
   set AGENTS_BASE_URL=http://127.0.0.1:8001
   set CORS_ORIGINS=http://localhost:3000
   uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
   ~~~

   Vérifiez notamment DATABASE_URL, JWT_SECRET, CORS_ORIGINS et les paramètres du fournisseur IA. La configuration locale SmartCampus utilise le port 55432; le port 5432 est réservé au service PostgreSQL Odoo sur les postes concernés.

4. Pour le Frontend :

   ~~~cmd
   cd smartcampus-frontend
   npm ci
   npm run dev
   ~~~

   Le Frontend est disponible sur http://localhost:3000. Pour les appels navigateur, le Backend doit autoriser l’origine http://localhost:3000 dans CORS_ORIGINS.

Les instructions détaillées du Backend sont dans [backend/README.md](backend/README.md), et celles du Frontend dans [smartcampus-frontend/README.md](smartcampus-frontend/README.md).

## Vérifications

Depuis backend/ :

~~~bash
python -m pytest -v
~~~

Depuis smartcampus-frontend/ :

~~~bash
npx tsc --noEmit
npm run lint
npm run build
~~~

Le script npm run build utilise Webpack selon la configuration actuelle du package.json.

Pour régénérer les graphiques d’évaluation SA-33, depuis la racine :

~~~bash
python agents/evaluation/generate_charts.py
~~~

Les tests PostgreSQL nécessitent une base explicitement jetable et une configuration adaptée. Ne les dirigez jamais vers une base partagée ou de production.
