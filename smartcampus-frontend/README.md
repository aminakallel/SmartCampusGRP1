<<<<<<< HEAD
=======
<<<<<<< HEAD:frontend/README.md
# SmartCampus AI — Frontend

Interface de la plateforme agentique d'orientation universitaire **SmartCampus AI**.
Le site est centré sur le chat : l'accueil propose une conversation avec l'assistant
IA pour découvrir les formations de l'**IIT** et de l'**ISB**, puis se préinscrire sur
le site de la faculté. L'espace équipe (dashboard) permet de suivre les candidatures.
=======
HEAD
>>>>>>> b99924237eac6ac9d5a03c7b3c7454407f32a473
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

<<<<<<< HEAD
## Configuration et authentification
=======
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
>>>>>>> b99924237eac6ac9d5a03c7b3c7454407f32a473

Copier le fichier d’exemple en `.env.local` une seule fois :

```bash
copy .env.example .env.local
>>>>>>> origin/roua:smartcampus-frontend/README.md
```

| Variable                         | Rôle                                                                | Valeur par défaut |
| -------------------------------- | ------------------------------------------------------------------- | ----------------- |
<<<<<<< HEAD
| `NEXT_PUBLIC_API_BASE_URL`       | URL de base du backend local.                                       | `http://localhost:8000` |
| `NEXT_PUBLIC_USE_MOCK_API`       | `"true"` pour forcer les données locales.                           | vide              |
| `NEXT_PUBLIC_PREINSCRIPTION_URL` | Destination externe de préinscription.                              | `https://nau.tn/` |
=======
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
>>>>>>> b99924237eac6ac9d5a03c7b3c7454407f32a473

`NEXT_PUBLIC_API_BASE_URL` est préconfiguré sur `http://localhost:8000`, l’URL
locale du backend Docker Compose. Démarrez ensuite le backend une première fois
avec `docker compose up -d --build` depuis `backend/`. Son code est monté en
volume et Uvicorn le recharge automatiquement : les modifications suivantes
ne nécessitent pas de reconstruction. Démarrez le frontend avec `npm run dev`
depuis `frontend/`. Pour activer l’inscription et la connexion, appliquer
`../backend/migrations/0006_sa28_utilisateur.sql` puis
`../backend/migrations/0007_password_reset_tokens.sql`. Les routes
`/inscription` et `/connexion` utilisent l’API et ne fonctionnent pas en mode mock.
Le bouton « Créer un compte » reste accessible à tout moment. La préinscription
vers le site externe est proposée seulement après vérification d’une session
candidat auprès du backend.

La récupération de mot de passe utilise `/mot-de-passe-oublie` et
`/reinitialiser-mot-de-passe`. Le backend doit être configuré avec un serveur
SMTP pour envoyer le lien de réinitialisation.

Le formulaire externe `https://nau.tn/` ne fait pas partie de SmartCampus et ne
reçoit pas le jeton SmartCampus. SmartCampus contrôle uniquement son propre bouton ;
le site externe doit lui-même appliquer toute restriction d’accès requise.

L’assistant et le catalogue peuvent continuer à utiliser les données locales de
démonstration (`lib/mock-data.ts`). L’historique n’est visible et enregistré que
pour un compte connecté, avec un stockage local séparé par compte ; il n’est pas
synchronisé avec le backend. Les visiteurs peuvent discuter, mais leurs échanges
ne sont pas conservés dans l’historique.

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
| `/inscription`            | Création d’un compte candidat              |
| `/connexion`              | Connexion candidat ou administrateur       |
| `/mot-de-passe-oublie`    | Demande de lien de réinitialisation        |
| `/reinitialiser-mot-de-passe` | Choix d’un nouveau mot de passe         |
| `/formations/iit`         | Catalogue de l’IIT                        |
| `/formations/isb`         | Catalogue de l’ISB                        |
| `/conditions-admission`   | Informations d’admission                  |
| `/a-propos`               | À propos de SmartCampus AI                |
<<<<<<< HEAD
| `/dashboard`              | Espace administrateur unique               |
=======
| `/dashboard`              | Espace admissions (responsables)          |
>>>>>>> origin/roua:smartcampus-frontend/README.md
>>>>>>> b99924237eac6ac9d5a03c7b3c7454407f32a473

Les comptes candidat ne peuvent pas accéder au tableau de bord. Le seul
administrateur doit être provisionné côté backend ; l’inscription publique ne
peut jamais créer un rôle administrateur.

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
