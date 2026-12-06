# SA-29 — Rattachement d’une conversation visiteur à un compte

## Objectif et contrat

Après inscription ou connexion, conserver l’historique d’une session visiteur et le rattacher au compte candidat authentifié. Le rattachement s’appuie sur les contrats partagés des SA-13, SA-25, SA-26 et SA-28 :

- `session_id` est un UUID v4 créé par SA-25;
- `conversation_id`, dates de création/expiration et messages sont ceux de la conversation SA-26 liée à cette session;
- l’UUID du compte vient du JWT vérifié par SA-28, jamais d’un champ fourni par le client;
- une transaction PostgreSQL met à jour ensemble le propriétaire de la session et celui de la conversation;
- les messages restent liés à la même conversation et ne sont ni copiés dans le profil candidat ni supprimés au rattachement.

## Parcours

1. Le visiteur crée une session; SA-25 crée la ligne `session_visiteur` et la conversation persistée.
2. Les messages et informations temporaires sont écrits dans la conversation SA-26.
3. Après inscription ou connexion, le client appelle `POST /api/v1/chat/rattacher` avec `X-Session-ID` et `Authorization: Bearer <JWT>`.
4. Le backend valide le JWT, l’existence et le rôle candidat du compte, l’UUID v4 de session, l’expiration et l’état courant.
5. PostgreSQL verrouille la ligne session/conversation et met à jour `utilisateur_id` et `rattachee_le` dans les deux lignes au sein de la même transaction.
6. Le service retourne les identifiants et le nombre de messages conservés. Les routes mémoire exigent ensuite le compte propriétaire ou un administrateur.

## Règles métier et cohérence

- Une session anonyme peut être consultée avec son UUID de session, qui sert de jeton de capacité. Elle ne doit pas être exposée comme un identifiant public devinable.
- Une session expirée non rattachée ne peut pas être revendiquée. Une session rattachée reste consultable par son compte même après l’expiration initiale de la session.
- Répéter le rattachement pour le même compte est idempotent et conserve le premier `rattachee_le`.
- Un autre compte ne peut pas reprendre la session ni la conversation déjà rattachée.
- Les messages restent ordonnés par `messages_conversation.ordre`; la limite de mémoire SA-26 conserve au plus 20 messages.
- Les champs d’attachement de `session_visiteur` et `conversations` doivent rester cohérents. En cas d’échec de l’une des mises à jour de rattachement, PostgreSQL annule la transaction entière.
- `utilisateur_id` est une FK vers `utilisateur.id`; les suppressions de session suppriment conversation et messages par cascade. La suppression d’un compte met le propriétaire à NULL selon la politique SA-13, sans incorporer l’historique au profil.

## Réponse et erreurs

Endpoint : `POST /api/v1/chat/rattacher`.

Entrées : en-tête `X-Session-ID` (UUID v4) et Bearer JWT valide. Le corps ne choisit jamais le propriétaire.

Réponse : `session_id`, `conversation_id`, `account_id`, `attached_at`, `already_attached` et `message_count`.

- `401` : Bearer absent, invalide ou expiré;
- `403` : compte authentifié qui n’a pas le rôle candidat;
- `404` : session absente ou expirée avant rattachement;
- `409` : session déjà prise par un autre compte ou données d’attachement incohérentes;
- `422` : en-tête absent ou session non conforme à UUID v4.

Les handlers globaux exposent l’enveloppe d’erreur SA-5.

## Persistance SQL

- `0001_users_profiles.sql` crée `utilisateur` et `session_visiteur` et définit la FK session → utilisateur.
- `0003_guest_conversations.sql` crée `conversations` (relation 1–1 avec la session) et `messages_conversation` (relation 1–N avec la conversation).
- `PostgresGuestConversationPersistence.attach_session()` effectue le rattachement transactionnel avec verrouillage `FOR UPDATE`.
- `PostgresConversationAttachmentRepository` adapte ce stockage au service d’attachement; `PostgresGuestSessionStore` et `PostgresMemoryRepository` partagent le même moteur.
- En configuration normale, PostgreSQL est utilisé. Le stockage en mémoire ne s’active que par `SESSION_STORAGE_USE_IN_MEMORY=true`, principalement pour les tests isolés.

La migration est fournie; elle doit être exécutée sur une base PostgreSQL 16 configurée avant d’affirmer que la persistance a été validée en production. Elle n’est pas appliquée à une base locale lors des tests unitaires.

## Tests

Les tests de service/API couvrent création de session et mémoire, inscription et connexion, conservation du `conversation_id` et des messages, répétition idempotente, conflit entre comptes, session manquante/expirée, cohérence SA-25/SA-26 et accès réservé au propriétaire.

`test_postgres_guest_conversations.py` fournit un test optionnel contre une base **jetable** PostgreSQL 16 avec pgvector définie explicitement par `TEST_SA29_DATABASE_URL`. Il applique les migrations et vérifie la relecture après nouvelle instance, le rattachement, la préservation des messages et le refus d’un second compte. Sans cette variable et une base disponible, ce test est ignoré; cela ne compte pas comme validation PostgreSQL réelle.
