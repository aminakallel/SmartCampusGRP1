# SA-50 — Synchronisation de l'index vectoriel

## Remplacement et visibilité

Un remplacement avec un nouveau SHA-256 est commité dans
`documents_officiels` avant le lancement du traitement SA-49. Un remplacement
identique conserve le comportement SA-48 et ne déclenche aucun traitement.
La recherche vectorielle joint `documents_officiels` et ne retourne que les
chunks dont `document_version` égale la version courante. Les anciens chunks
peuvent rester physiquement présents après un échec d'indexation, mais ne sont
plus visibles dans les résultats à partir du commit de la nouvelle version.

La persistance finale prend `SELECT ... FOR UPDATE` sur le document, vérifie sa
version et son empreinte, puis appelle `VectorChunkRepository.replace_document`
sur la même session. Le repository committe le DELETE et l'INSERT dans une
transaction unique. Un remplacement obsolète ou un document supprimé avant ce
verrouillage est rejeté. Une suppression ou un changement de version concurrent
est sérialisé par le verrou PostgreSQL. Les claims SA-49 continuent de protéger
une paire document/version.

Si l'insertion échoue, le repository rollback la suppression des chunks
précédents. Ceux-ci peuvent rester en base, mais le filtre de version courante
les masque. Un retry explicite de l'état `failed` peut relancer l'indexation ;
une version qui n'est plus courante est rejetée avant le claim et ne peut pas
remplacer l'index de la version courante.

## Suppression du document et blob local

La suppression SQL du document cascade vers `document_chunks` et
`document_processing_states`. Il ne faut pas appeler une suppression vectorielle
séparée après le DELETE. Si le blob local ne peut pas être retiré après le commit,
le service journalise l'échec et la clé de stockage ; le document en base est
déjà supprimé et l'API conserve sa réponse de suppression. Un nouvel appel sur
le même identifiant conserve le 404 existant.

### Identifier un blob orphelin

Procéder d'abord sans effacer de fichier :

1. Confirmer le chemin exact `DOCUMENT_STORAGE_DIR` utilisé par l'application.
2. Lire les clés encore référencées, sans les copier dans des logs publics :

   ```sql
   SELECT cle_stockage FROM public.documents_officiels ORDER BY cle_stockage;
   ```

3. Lister les fichiers `*.pdf` du seul répertoire configuré et comparer chaque
   nom sans extension aux clés renvoyées par la base. Un fichier absent de la
   liste n'est qu'un candidat ; vérifier les logs de l'échec et s'assurer qu'une
   sauvegarde/restauration ou un upload n'est pas en cours.
4. Faire valider l'identifiant du fichier candidat, puis supprimer uniquement
   ce fichier précis depuis le répertoire confirmé. Ne jamais effectuer de
   suppression récursive ou de wildcard global.
5. Relister les clés et fichiers pour confirmer le résultat.

Il n'y a pas de tâche automatique de nettoyage, worker, outbox ni mécanisme de
retry du système de fichiers dans SA-50.

## Limites transactionnelles

Le document/bloc local et PostgreSQL ne partagent pas de transaction. Pour un
remplacement, un échec de traitement laisse la nouvelle version du document et
le blob courant en place ; le statut SA-49 passe à `failed` si l'écriture d'état
fonctionne. Pour une suppression, PostgreSQL et la cascade sont atomiques, mais
le retrait du blob est post-commit et peut échouer. Le log et la procédure
manuelle ci-dessus sont le recours prévu.

La recherche masque les versions anciennes, mais leur nettoyage physique après
un échec n'est pas automatique. Une version `processing` abandonnée suit la
procédure manuelle SA-49. Une défaillance de la base empêchant d'écrire l'état
`failed` nécessite une investigation opérationnelle.
