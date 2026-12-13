# Rapport QA — SA-22 (fiabilité des API)

Date de cette mise à jour : 4 décembre 2026
Branche : `yasmin`
Verdict : **PARTIAL** — les tests valident les endpoints catalogue livrés, y compris leur lecture PostgreSQL réelle. Les API métier non implémentées et leurs autorisations restent hors couverture.

## Exigence déterminante

SA-22 doit vérifier les API progressivement. Le professeur a précisé que des API basées uniquement sur des données simulées ne suffisent pas : il faut aussi démontrer la lecture des données du projet depuis PostgreSQL. Les tests mock restent utiles pour les contrats HTTP, mais ne constituent pas cette preuve.

## Changements préparés

- `app/catalogue_consultation/repository.py` conserve `MockCatalogueRepository` pour les tests existants et injecte maintenant `PostgresCatalogueRepository` par défaut via `get_db`.
- `app/catalogue_consultation/postgres_repository.py` lit les lignes publiées de `formations_parcours`, joint `etablissements`, agrège `criteres_admission` dans une seule requête et filtre l’établissement actif et le statut `PUBLIE` en SQL. Les recherches gardent la normalisation insensible aux accents en Python. Les erreurs SQL remontent au handler global, qui renvoie une erreur 500 assainie.
- `migrations/0005_sa22_catalogue_api.sql` ajoute un `slug` persistant unique et nullable et permet une durée inconnue. Elle est explicitement à appliquer une seule fois. Son diagnostic avant/après identifie les formations publiées qui resteraient sans slug; aucun slug n’est généré et aucune donnée n’est mise à jour ou supprimée. Ces lignes resteront masquées par le repository jusqu’à attribution d’un slug stable approuvé.
- `scripts/import_catalogue_json.py` vérifie la cible exacte `127.0.0.1:55433/smartcampus_test` avec le pilote `postgresql+psycopg`, exige l’option explicite, puis importe les 33 entrées candidates par codes IIT/ISB. Il prévalide tout le document avant la première requête SQL et rejette les identités en doublon. Il insère sans écrasement, compare tous les champs après conflit et échoue en cas de divergence. La transaction de `main()` est atomique.
- `tests/test_catalogue_json_import.py` ajoute des cas unitaires pour les mauvaises cibles (dont le port 55432), l’absence de création du moteur en cas de refus, et les identités JSON dupliquées. L’idempotence et le refus de modifier un contenu divergent ont été vérifiés dans les tests PostgreSQL.
- `tests/test_catalogue_postgres_repository.py` couvre la projection SQL vers API, les critères, les filtres, la recherche accent-insensible et le refus d’un type inconnu.
- `tests/test_catalogue_postgres_integration.py` contient maintenant 12 cas PostgreSQL HTTP, dont un conflit de slug divergent qui doit préserver les valeurs initiales. Il exige exclusivement `SA22_TEST_DATABASE_URL` ciblant `127.0.0.1:55433/smartcampus_test`, vérifie le schéma attendu et annule sa transaction externe en fin de test. Les sessions HTTP utilisent un savepoint joint à cette transaction. La connexion partagée est utilisée séquentiellement; l’exécution parallèle de ces tests n’est pas prise en charge.

Les endpoints restent `GET /api/v1/catalogue/programmes` et `GET /api/v1/catalogue/programmes/{slug}`. Les réponses conservent `id == slug`, les champs publics et leur forme. La durée nulle apparaît comme `À renseigner`; une durée numérique apparaît au format `N semestres`. Les critères non nuls sont rendus dans l’ordre `priorite`, puis ID; sans critère, `prerequis` vaut `[]`. Un débouché texte devient une liste à un élément; valeur absente donne `[]`.

## Transfert des 33 entrées JSON et limites de provenance

L’inspection statique confirme 33 entrées, réparties entre IIT et ISB. Pour chacune, `id == slug`; toutes les durées sont `À renseigner`; `prerequis` et `debouches` sont vides; `statut` est `publiee`. Le transfert conserve les slugs, noms, établissements, niveaux connus, descriptions, mots-clés, liens et statuts.

Les données de `programmes.json` restent des données candidates non officiellement vérifiées. L’importeur les marque comme telles dans `source_reference`. Il n’associe aucun programme aux deux formations fictives `DEMO-IIT-INFO-LIC` et `DEMO-ISB-GEST-LIC`. Il résout seulement les établissements IIT/ISB par leur code; ces établissements doivent exister et être actifs.

Le schéma SA-12 exige aussi `modalite` et `langue_enseignement`, absentes du JSON; l’importeur y écrit explicitement `Non renseignée` (valeurs internes non présentées dans l’API). La durée inconnue est enregistrée en `NULL`, sans inventer un nombre. Les prérequis non vides ne sont pas encore transférables vers `criteres_admission` sans règle de conversion approuvée; l’importeur échoue explicitement. Les débouchés vides sont enregistrés en `NULL`; plusieurs débouchés texte ne sont pas acceptés par l’importeur car la colonne actuelle ne peut pas les représenter sans perte.

Le niveau est converti uniquement pour les valeurs observées (`Préparatoire`, `Licence`, `Ingénierie`, `Master`, `Architecture`) vers leur forme SQL majuscule explicite. Une valeur inconnue provoque une erreur générique assainie; aucune correspondance implicite n’est inventée.

## Résultats d’exécution

Environnement : WSL Ubuntu 24.04.4 (Linux), Python 3.12.3, pytest dans `backend/.venv`.

| Commande | Résultat réel |
|---|---|
| Validation WSL complète du 4 décembre 2026 | Depuis `backend/` : `PYTHONPATH=. .venv/bin/python -m pytest -v tests/test_catalogue_json_import.py tests/test_catalogue_postgres_repository.py tests/test_catalogue_postgres_integration.py tests/test_catalogue_consultation.py tests/test_sa22_catalogue_contract.py` : **67 passed, 0 failed, 0 skipped**, 1 avertissement Starlette/AnyIO. |

Les 12 tests PostgreSQL ont réellement été exécutés sur `127.0.0.1:55433/smartcampus_test`. Ils couvrent l’import, l’idempotence, le refus d’écraser une ligne divergente, les réponses HTTP list/detail, les filtres, la visibilité, les critères et l’assainissement des erreurs SQL. La fixture échoue en présence de formations publiées préexistantes et annule ses écritures temporaires par rollback. Les deux tests historiques de recherche et de cohérence détail/liste utilisent explicitement `MockCatalogueRepository` avec le JSON local et interdisent l’accès à `get_db`.

Le résultat de 67 tests confirme le périmètre catalogue livré et les scénarios mock concernés. Il ne prouve pas les fonctionnalités d’API absentes ni des autorisations métier; aucun endpoint métier protégé correspondant n’est disponible dans ce lot.

## Tests non exécutés / preuves manquantes

- Les 12 tests PostgreSQL d’intégration et les deux tests historiques utilisant `MockCatalogueRepository` ont été exécutés avec succès; ils font partie du résultat global **67 passed, 0 failed, 0 skipped**, avec 1 avertissement Starlette/AnyIO.
- La suite Backend complète n’a pas été exécutée dans cette validation.
- Les autorisations métier réelles ne sont pas couvertes tant que les API protégées correspondantes ne sont pas livrées.
- Les données de `programmes.json` restent candidates et non officiellement vérifiées; les tests ne leur confèrent pas un statut officiel.
- Le PostgreSQL principal sur le port 55432 n’a pas été utilisé pour cette validation.

## Reproduction de la validation effectuée

La validation exécutée dans WSL Ubuntu 24.04.4 depuis `backend/` se reproduit exactement avec :

```bash
PYTHONPATH=. .venv/bin/python -m pytest -v tests/test_catalogue_json_import.py tests/test_catalogue_postgres_repository.py tests/test_catalogue_postgres_integration.py tests/test_catalogue_consultation.py tests/test_sa22_catalogue_contract.py
```

Pour cette validation, les migrations requises avaient déjà été préparées et appliquées sur la base isolée `127.0.0.1:55433/smartcampus_test`. Ne les rejouez pas pour reproduire les tests. `SA22_TEST_DATABASE_URL` doit cibler exactement cette base; les tests refusent une autre cible, ne démarrent pas Docker et n’appliquent aucune migration.

## Verdict et actions restantes

La validation WSL rapportée est **67 passed, 0 failed, 0 skipped**, avec un avertissement Starlette/AnyIO. Les 12 tests PostgreSQL ont été exécutés sur la base isolée indiquée. La suite Backend complète et les autorisations des API métier ne sont pas validées. Les données candidates ne sont pas officiellement vérifiées.

**SA-22 reste PARTIAL.** Les tests valident le périmètre catalogue actuellement livré, mais ne prouvent pas les fonctionnalités API non implémentées, notamment les autorisations métier. Toute donnée transférée depuis le JSON doit rester identifiée comme candidate non officiellement vérifiée.
