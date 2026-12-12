# Backend SmartCampus

API FastAPI regroupant l'authentification, le catalogue de formations, les sessions
visiteur, le chat et les services LLM.

Les comptes utilisent PostgreSQL par défaut (`AUTH_USER_STORE=postgres`). Pour le
développement local sans base de comptes, `AUTH_USER_STORE=memory` sélectionne le
fichier `.smartcampus_memory_users.json` dans `backend`; ce fichier reste local et
doit être conservé hors Git. Si aucun administrateur n'y existe, définir
`SMARTCAMPUS_DEMO_ADMIN_PASSWORD`.

## Lancer (Windows PowerShell, depuis le dépôt)

    cd .\backend
    .\.venv\Scripts\Activate.ps1
    python -m pip install -r requirements.txt
    python -m uvicorn app.main:app --reload

Si PowerShell bloque l'activation dans la session courante :

    Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
    .\.venv\Scripts\Activate.ps1

Créer `backend\.env` à partir de `.env.example`, puis vérifier `DATABASE_URL`,
`AUTH_USER_STORE`, `JWT_SECRET` et `CORS_ORIGINS` selon le mode choisi. La base
PostgreSQL locale SmartCampus utilise le port `55432` (le port `5432` est réservé
à Odoo). L'état du service est disponible sur `http://127.0.0.1:8000/health` et
celui de la base sur `/health/db`.

Documentation interactive : http://127.0.0.1:8000/docs

## Fournisseur IA local

Par défaut, le backend appelle Ollama directement sur `127.0.0.1:11434` avec le
modèle `mistral:instruct`. Vérifier qu'Ollama est démarré et que le modèle est
installé (`ollama pull mistral:instruct` si nécessaire). Ce mode ne requiert pas
un deuxième serveur Agents.

Le service Agents d'Amina reste disponible en option : définir
`LLM_PROVIDER=agents` et `AGENTS_BASE_URL=http://127.0.0.1:8001`, puis démarrer
`agents.app:app` sur le port 8001 dans une seconde fenêtre PowerShell.

## Tester

Depuis `backend` : `python -m pytest`.

Les comptes sont authentifiés par JWT. Les routes de catalogue historiques utilisant
`X-Role` ne doivent être utilisées qu'en développement; cet en-tête est bloqué en
production.

## Tester avec Swagger

Les routes d'écriture demandent le champ `x-role` = `admin`.

1. `POST /api/v1/formations` (x-role = admin, `etablissement_id` = 1) : 201, statut BROUILLON.
2. `GET /api/v1/formations` sans rôle : liste vide (seules les formations PUBLIE sont publiques).
3. `PATCH /api/v1/formations/1` avec `{"statut": "PUBLIE"}` (admin) : la formation devient visible.
4. `GET /api/v1/formations` sans rôle : la formation apparaît.
5. `POST /api/v1/formations/1/criteres` (admin) : ajoute un critère d'admission.
6. `DELETE /api/v1/formations/1` (admin) : ARCHIVE la formation (elle n'est pas effacée).
7. Erreurs attendues : 403 (pas admin), 404, 409 (code_parcours déjà utilisé), 422 (données invalides),
   toutes au format `{"error": {"code": "...", "message": "..."}}`.

## Modèle de données (SA-12)

**Etablissement** : id, code (unique), nom, ville, site_web, est_actif.

**FormationParcours** : id, etablissement_id, code_parcours (unique), type_parcours (LICENCE, PREPA,
INGENIERIE, etc., en majuscules), titre, duree_semestres (> 0), resume, objectifs_pedagogiques,
debouches (texte), modalite, langue_enseignement, tags_interets (liste), statut (BROUILLON | PUBLIE |
ARCHIVE, défaut BROUILLON), source_reference, source_url, derniere_synchro_at.

**CritereAdmission** : id, parcours_id, niveau_requis, filieres_acceptees (liste), score_ou_moyenne_min
(0 à 999.99), prerequis_matieres, modalites_admission, priorite (défaut 1).

La table `documents_catalogue_rag` (corpus RAG, pgvector) est hors périmètre de SA-20.

## Routes (/api/v1)

| Méthode | Route | Rôle |
|---|---|---|
| POST | /formations | admin |
| GET | /formations (filtres : etablissement, type_parcours, limit, offset ; statut = admin) | tous |
| GET | /formations/{id} | tous (PUBLIE) / admin (tous statuts) |
| PATCH | /formations/{id} | admin |
| DELETE | /formations/{id} (archive) | admin |
| GET / POST | /formations/{id}/criteres | tous / admin |
| GET / PATCH / DELETE | /criteres/{id} | tous / admin / admin |
| GET | /etablissements | tous |

Règles : visibilité publique = formations PUBLIE d'un établissement actif ; code_parcours unique ;
l'établissement doit exister et être actif ; DELETE archive au lieu d'effacer.

## Brancher une vraie base plus tard

Toute la gestion du stockage est dans `app/repositories/formation_repository.py`
(classe `InMemoryCatalogueRepository`). Une autre classe avec les mêmes méthodes pourra la remplacer
dans `app/api/dependencies.py` sans modifier les routes ni le service.

## Points à valider (non tranchés)

- Liste complète des valeurs de `type_parcours` (notamment ISB) : pas de liste fermée pour l'instant.
- Aucune table de tarifs dans SA-12 alors que SA-19 parle de tarifs officiels.
- Nom officiel de l'ISB, ville et sites web (données de départ provisoires).
- Partage des GET des critères avec SA-21 (consultation des conditions d'admission).

Le test réel de persistance SQL est activé uniquement avec `TEST_DATABASE_URL` pointant sur une base PostgreSQL jetable après application de la migration SA-17. Il crée puis supprime un compte de test et contrôle inscription, lecture depuis une nouvelle instance du dépôt, connexion et validation du JWT depuis la ligne SQL persistée.

## SA-41 — Documents officiels

L'API `/api/v1/documents` permet de téléverser des PDF (20 Mio maximum), consulter les documents publiés, modifier leurs métadonnées, publier/dépublier, télécharger et supprimer. Les opérations de gestion et l'accès aux brouillons sont réservés au rôle `admin`.

Appliquer `migrations/0006_documents_officiels.sql` après `0001_users_profiles.sql`. Les métadonnées sont enregistrées dans `public.documents_officiels`; les fichiers sont conservés hors du répertoire web dans `DOCUMENT_STORAGE_DIR` (par défaut `storage/documents` depuis le répertoire backend).

SA-42 ajoute le numéro de version (`0007_sa42_documents_versions.sql`). `PUT /api/v1/documents/{id}/file` enregistre une nouvelle révision PDF dans le stockage privé, recalcule son empreinte SHA-256 et sa taille, puis incrémente la version. Une nouvelle révision repasse en brouillon et doit être republiée explicitement.

## SA-46 — Index vectoriel documentaire

La migration additive `migrations/0008_sa46_vector_chunks.sql` active pgvector
et crée `public.document_chunks`, liée aux documents SA-41. Elle conserve une
version de document par lot indexé, les métadonnées SA-45 et un vecteur
`vector(768)`. L'image PostgreSQL 16 des fichiers Compose est
`pgvector/pgvector:pg16`. Appliquer les migrations avec `python scripts/migrate.py`
sur une base isolée ou l'environnement prévu; aucun service n'est démarré ici.

`app.documents.vector_repository.VectorChunkRepository` fournit le remplacement
transactionnel d'un document indexé, la suppression, le nettoyage des versions
anciennes et la recherche exacte classée par distance cosine (`<=>`). Les filtres
document et JSONB sont paramétrés. `app.documents.e5_provider.E5EmbeddingProvider`
charge à la demande le modèle `intfloat/multilingual-e5-base`; il ajoute
`passage:`/`query:`, vérifie au tokenizer la limite de 512 tokens et échoue
explicitement au lieu de tronquer. L'installation de ses dépendances permet le
téléchargement du modèle seulement lors de sa première utilisation réelle.

Les tests SA-46 sont unitaires et utilisent des doubles en mémoire. Aucun test
PostgreSQL SA-46 n'est activé car aucune base pgvector isolée n'a été configurée
et vérifiée; les tests ne doivent jamais viser la base de développement.
