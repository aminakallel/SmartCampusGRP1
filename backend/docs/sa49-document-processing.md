# SA-49 — Traitement et indexation des documents

## État du traitement

`public.document_processing_states` sépare le traitement technique du statut de
publication (`BROUILLON`/`PUBLIE`). Une ligne est identifiée par le couple
`(document_id, document_version)` et retient l'empreinte SHA-256, le statut, le
nombre de tentatives, le statut et les avertissements d'extraction, les dates
de traitement et un code d'erreur non sensible. La FK vers
`documents_officiels(id)` utilise `ON DELETE CASCADE`.

Les statuts sont `pending`, `processing`, `indexed` et `failed`. Le service crée
ou retrouve la ligne par `INSERT ... ON CONFLICT DO NOTHING`, puis tente une
transition conditionnelle vers `processing` uniquement depuis `pending` ou
`failed`, avec une empreinte correspondante. Il ne démarre le pipeline que si
la mise à jour retourne une ligne. Le claim est commité avant l'extraction.
Il n'existe pas de reprise automatique ni de délai d'expiration.

L'upload écrit d'abord le blob et committe les métadonnées du document. La route
déclenche ensuite `DocumentProcessingService`; ses sessions d'état et de
repository sont nouvelles et indépendantes de la session d'upload. Le provider
SA-46 est lazy. Le remplacement de fichier n'est pas raccordé à l'orchestrateur
dans SA-49.

Une extraction `partial` peut être indexée si elle fournit des chunks ; son
statut et ses avertissements restent stockés. Une extraction `invalid` ou sans
chunk exploitable devient `failed`. Les erreurs de provider ou de repository
sont enregistrées sous forme de codes génériques. Le document et son blob restent
en place si le traitement échoue après le commit de l'upload.

## Récupération manuelle d'un état abandonné

Il n'y a pas de timeout ni de reprise automatique. Avant d'exécuter la requête,
l'opérateur doit confirmer par les moyens d'exploitation que le processus
correspondant est arrêté. Remplacer les trois valeurs par l'identité exacte du
document, de sa version et de son empreinte ; vérifier qu'une seule ligne est
retournée. Une mise à jour retournant zéro ligne indique que l'état ne correspond
plus aux conditions attendues et demande une investigation.

```sql
UPDATE public.document_processing_states
SET status = 'failed',
    error_code = 'manual_recovery',
    finished_at = now(),
    updated_at = now()
WHERE document_id = '<document-uuid>'::uuid
  AND document_version = <version>
  AND source_sha256 = '<64-character-sha256>'
  AND status = 'processing'
RETURNING document_id, document_version, source_sha256, status, attempt_count;
```

Cette requête ne relance pas le traitement. Une nouvelle tentative doit être
déclenchée explicitement par un opérateur via le contexte applicatif, en appelant
`DocumentProcessingService.process_document` pour la même version et empreinte.

## Limites

Sans file de tâches ni outbox, un arrêt du processus après le commit de l'upload
mais avant la création de l'état peut laisser un document sans ligne de
traitement. Si le processus tombe après le claim, l'état reste `processing`
jusqu'à la récupération manuelle. Le commit de l'index vectoriel SA-46 et le
commit du statut `indexed` sont deux transactions séparées ; après un échec de
mise à jour d'état, une reprise explicite peut recalculer puis remplacer le lot
vectoriel de cette version.
