# SmartCampus AI — Frontend

Interface Next.js de SmartCampus AI pour présenter les formations de l’IIT et de l’ISB, proposer un assistant d’orientation et donner accès aux espaces candidat et administrateur.

## Technologies et prérequis

- Next.js 16 avec App Router
- React 19 et TypeScript
- Tailwind CSS 4
- Node.js 20.9 ou supérieur et npm

## Installation et démarrage

Depuis ce dossier :

~~~bash
npm ci
npm run dev
~~~

Ouvrez http://localhost:3000. npm ci installe les versions fixées dans package-lock.json.

## Configuration API

La configuration est lue depuis les variables d’environnement préfixées par NEXT_PUBLIC_, qui sont incluses dans le code navigateur. N’y placez jamais de secret.

Le dépôt fournit .env.example. Avant de créer .env.local, vérifiez qu’il n’existe pas déjà afin de préserver une configuration locale. Sous Ubuntu/WSL :

~~~bash
if [ ! -e .env.local ]; then cp .env.example .env.local; fi
~~~

| Variable | Fonction | Valeur d’exemple |
|---|---|---|
| NEXT_PUBLIC_API_BASE_URL | URL de base du Backend FastAPI | http://localhost:8000 |
| NEXT_PUBLIC_USE_MOCK_API | Force le mode mock avec true; si elle est vide, le mode dépend de l’URL API | vide |
| NEXT_PUBLIC_PREINSCRIPTION_URL | Destination externe du formulaire de préinscription | https://nau.tn/ |

Quand NEXT_PUBLIC_API_BASE_URL est vide, le Frontend utilise les données locales de démonstration. Quand l’API est configurée et que le mode mock n’est pas forcé, les services appellent le Backend. Le catalogue utilise les routes /api/v1/catalogue/programmes; l’assistant envoie ses messages à /api/v1/conversation/message. L’authentification utilise les routes /api/v1/auth.

Pour les requêtes depuis le navigateur, configurez le Backend pour autoriser l’origine locale http://localhost:3000 dans CORS_ORIGINS.

Le bouton de préinscription utilise l’URL externe configurée. Ce site externe ne fait pas partie de SmartCampus et ne reçoit pas le jeton d’authentification SmartCampus.

## Routes de l’application

| Route | Fonction |
|---|---|
| / | Accueil |
| /chat | Assistant |
| /formations/iit | Catalogue IIT |
| /formations/isb | Catalogue ISB |
| /conditions-admission | Informations d’admission |
| /a-propos | Présentation du projet |
| /inscription | Création d’un compte candidat |
| /connexion | Connexion |
| /mot-de-passe-oublie | Demande de réinitialisation du mot de passe |
| /reinitialiser-mot-de-passe | Réinitialisation du mot de passe |
| /preinscription | Parcours de préinscription |
| /admin | Redirection selon le rôle connecté |
| /dashboard | Espace administrateur |
| /dashboard/admin | Administration des comptes |
| /dashboard/formations | Gestion des formations |
| /dashboard/journal | Journal du tableau de bord |

L’inscription publique crée un compte candidat; elle ne permet pas de créer un administrateur. Les protections de rôle doivent aussi être appliquées par le Backend.

Les comptes de démonstration éventuels sont fictifs, destinés au développement local et visibles dans le code client. Ils ne constituent pas une authentification sûre; n’utilisez aucun identifiant réel et ne réutilisez jamais ces comptes en production.

La récupération du mot de passe nécessite un serveur SMTP configuré côté Backend. Le formulaire externe de préinscription ne fait pas partie de SmartCampus et ne reçoit pas le jeton SmartCampus.

## Scripts disponibles

| Commande | Fonction |
|---|---|
| npm run dev | Serveur de développement |
| npm run build | Build de production avec Webpack |
| npm start | Serveur de production |
| npm run lint | Vérification ESLint |

## Structure principale

~~~text
app/                 Pages App Router et routes de l’application
components/          Composants de mise en page, chat et interface
lib/                 Configuration, clients API, services et données de démonstration
public/              Images et ressources statiques
types/               Types partagés
~~~

## Comportement de démonstration

Le catalogue et l’assistant peuvent utiliser les données locales de lib/mock-data.ts. En mode API, les services interrogent le Backend configuré. Les contenus de démonstration ne sont pas tous des informations officielles; les conditions ou débouchés absents des données sont à vérifier auprès de l’établissement concerné.

L’historique de conversation dispose de composants de stockage dans le navigateur; sa persistance côté serveur dépend du mode et des routes Backend utilisées. L’image du campus publiée dans public/images/campus-iit-isb.webp est utilisée par l’interface. L’application est responsive et propose des thèmes clair et sombre.

L’interface inclut les catalogues IIT/ISB, le chat, les pages d’information et les écrans candidat/admin. La disponibilité réelle de chaque opération dépend des routes et des services Backend correspondants.
