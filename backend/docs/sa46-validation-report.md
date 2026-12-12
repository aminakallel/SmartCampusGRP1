# SA-46 — Rapport de validation technique

## Synthèse et statut

La validation du schéma PostgreSQL et les tests unitaires de SA-46 ont réussi. Un test d’intégration a aussi exercé le repository sur la base isolée `smartcampus_test`.

**Verdict : VALIDÉE — tests unitaires et intégration PostgreSQL réussis.** Les réserves restantes concernent `delete_older_versions()`, l’intégration complète SA-44 → SA-45 → SA-46, ainsi que l’absence de tests de charge et de benchmark.

## Périmètre et architecture

SA-46 ajoute la migration `backend/migrations/0008_sa46_vector_chunks.sql`, la table `public.document_chunks` et le support pgvector. La colonne `embedding` est déclarée en `vector(768)`. Le repository `VectorChunkRepository` fournit les opérations de remplacement de chunks d’un document, de suppression, de nettoyage de versions et de recherche exacte par distance cosine. Le provider `E5EmbeddingProvider` cible `intfloat/multilingual-e5-base`, ajoute les préfixes `passage:` et `query:`, vérifie la limite de 512 tokens et charge le modèle à la demande.

## Tests unitaires

La commande suivante a été exécutée depuis `backend` avec les dépendances du projet dans un environnement Python temporaire, hors dépôt :

```text
python -m pytest tests/test_e5_provider.py tests/test_vector_repository.py tests/test_embeddings.py tests/test_document_chunking.py -q
```

**Résultat observé :** `31 passed, 1 warning in 1.59s`, code de sortie `0`. L’avertissement est une dépréciation Starlette/AnyIO concernant `BlockingPortal`; il n’a pas fait échouer les tests.

`tests/test_vector_repository.py` utilise une session simulée. Ces 31 tests ne constituent donc pas un test d’intégration du repository contre PostgreSQL.

## Test d’intégration PostgreSQL réel

Le test d’intégration a été exécuté contre la base isolée `smartcampus_test`, accessible via `127.0.0.1:55433` :

```bash
/tmp/smartcampus-sa46-venv/bin/python -m pytest --noconftest tests/test_vector_repository_postgres.py -v -s
```

**Résultat communiqué :** `1 passed in 1.58s`.

Ce test a validé réellement, sur PostgreSQL, l’insertion de chunks, la recherche par distance cosinus, les filtres, le remplacement des chunks, leur suppression et la suppression en cascade liée à la FK. La commande et son résultat sont consignés tels qu’ils ont été fournis; ils n’ont pas été relancés lors de la mise à jour de ce rapport.

## Vérifications PostgreSQL communiquées

Les vérifications PostgreSQL communiquées pour la base de test SA-46 sont :

- PostgreSQL 16 avec l’image `pgvector/pgvector:pg16`;
- conteneur isolé `sa46-pgvector-test`, mappé sur `127.0.0.1:55433`;
- base `smartcampus_test` et volume `sa46-pgvector-data`;
- 12 migrations consignées dans `schema_migrations`;
- extension `vector` version `1.0.0` activée;
- table `document_chunks` créée, avec `embedding` de type `vector(768)`;
- clé étrangère vers `documents_officiels(id)` avec suppression en cascade;
- contraintes et index contrôlés avec PostgreSQL.

Ces résultats couvrent la présence et la structure du schéma. Le test d’intégration décrit ci-dessus apporte séparément la preuve d’exécution réelle des opérations couvertes du repository.

## Preuves disponibles et commandes de vérification

Les preuves consignées sont les deux commandes pytest et résultats ci-dessus, ainsi que les résultats de schéma PostgreSQL communiqués. Les commandes ci-dessous permettent de reproduire les contrôles de conteneur et de schéma; elles sont documentées ici et **n’ont pas été exécutées lors de la mise à jour de ce rapport**.

Vérifier le conteneur et son port :

```powershell
docker inspect --format '{{.Name}}|{{.Config.Image}}|{{.State.Running}}' sa46-pgvector-test
docker port sa46-pgvector-test 5432/tcp
```

Vérifier l’identité de la base, le registre des migrations, l’extension, le type de vecteur, la FK et les index :

```powershell
docker exec sa46-pgvector-test psql -X -v ON_ERROR_STOP=1 -U smartcampus_test -d smartcampus_test -c "SELECT current_database(), current_user; SELECT count(*) AS migrations FROM public.schema_migrations; SELECT extname, extversion FROM pg_extension WHERE extname = 'vector'; SELECT format_type(a.atttypid, a.atttypmod) AS embedding_type FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relname = 'document_chunks' AND a.attname = 'embedding' AND a.attnum > 0 AND NOT a.attisdropped; SELECT conname, contype, confdeltype FROM pg_constraint WHERE conrelid = 'public.document_chunks'::regclass; SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' AND tablename = 'document_chunks' ORDER BY indexname;"
```

Ces vérifications de schéma sont en lecture seule. Les opérations d’écriture et suppression du repository ont été exercées par le test d’intégration indiqué plus haut.

## Réserves restantes

Les éléments suivants ne sont pas couverts par les preuves consignées :

- `delete_older_versions()` n’a pas été testé séparément;
- le pipeline complet SA-44 → SA-45 → SA-46 reste à valider de bout en bout;
- aucun test de charge ni benchmark n’a été effectué.

Le test d’intégration cible uniquement `smartcampus_test` via `127.0.0.1:55433`. Il valide `TEST_DATABASE_URL` avec `tests/postgres_target.py`; il ne doit jamais utiliser `DATABASE_URL` ni le port de développement `55432`. Le repository accepte actuellement les vecteurs nuls; les recherches cosinus d’intégration doivent employer des vecteurs non nuls.

## Écart documentaire connu

`backend/README.md` et `backend/docs/sa46-vector-database.md` contiennent encore une mention indiquant qu’aucune base pgvector isolée n’était configurée ou vérifiée. Cette mention est antérieure aux résultats consignés ici; ces deux fichiers n’ont pas été modifiés dans le cadre de cette demande.
