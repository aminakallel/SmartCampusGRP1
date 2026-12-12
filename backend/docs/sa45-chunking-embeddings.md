# SA-45 — Découpage et contrat d'embeddings

## Périmètre

Le package `app.documents.chunking` transforme un `ExtractionResult` versionné
de SA-44 en `ChunkingResult`. `app.documents.embeddings` définit une interface
de fournisseur et valide ses réponses. Ces modules sont synchrones et sans effet
de bord : ils ne lisent ni n'écrivent de fichiers, n'appellent aucune route, ne
se connectent pas à PostgreSQL et ne choisissent aucune base vectorielle.

Le contrat de SA-44 reste inchangé. Les résultats `partial` peuvent fournir des
chunks à partir des segments lisibles ; leur statut et leurs avertissements sont
conservés. Un résultat `invalid` retourne un lot vide avec le motif source
préservé. Les segments vides sont ignorés.

## Contrat JSON de sortie

Chaque lot expose le statut de l'extraction source et une liste ordonnée de
chunks. Un chunk contient :

```json
{
  "schema_version": "1.0",
  "chunker_version": "1",
  "chunk_id": "UUID déterministe",
  "document_id": "identifiant SA-44 ou null",
  "source_filename": "guide.pdf",
  "title": "Guide fictif",
  "page_number": 3,
  "section": "Admission",
  "block_type": "paragraph",
  "chunk_index": 0,
  "text": "Passage conservé avec son contexte...",
  "metadata": {
    "source_key": null,
    "source_block_indices": [4, 5],
    "source_page_numbers": [3],
    "source_page_start": 3,
    "source_page_end": 3,
    "paragraph_group_char_start": 0,
    "paragraph_group_char_end": 812,
    "overlap_chars": 0,
    "table_rows": null,
    "table_row_start": null,
    "table_row_end": null,
    "oversized_table_row": false,
    "extraction_schema_version": "1.0",
    "extraction_status": "complete",
    "extraction_warnings": []
  }
}
```

`ChunkingResult` ajoute `source_filename`, `source_title`, `document_id`,
`source_key`, le statut et les avertissements de l'extraction, même quand le lot
est vide. Les modèles interdisent les champs supplémentaires non déclarés.

## Règles et paramètres

- La configuration par défaut est de 1 200 caractères avec 120 caractères
  d'overlap. `target_chars`, `overlap_chars` et `chunker_version` peuvent être
  fournis par `ChunkingConfig`; l'overlap doit rester inférieur à la cible.
- Les caractères Unicode sont comptés directement. Les frontières de phrases
  (`.`, `!`, `?`, `؟`) sont privilégiées dans la moitié finale de la fenêtre,
  puis les espaces ; une phrase sans frontière exploitable est coupée à la cible.
- Les paragraphes adjacents d'une même section sont regroupés puis découpés.
  L'overlap est appliqué uniquement à ces groupes ; les blocs ne traversent pas
  une section ou un tableau.
- Les titres restent des chunks `heading` distincts et deviennent le contexte
  de section pour les blocs suivants. Les passages courts non vides ne sont pas
  supprimés.
- Les tableaux ne sont jamais mélangés aux paragraphes. Les rangées/cellules
  SA-44 sont conservées dans `metadata.table_rows`, avec des indices de rangée
  début inclus/fin exclue. Les rangées sont regroupées sans overlap. Une rangée
  plus longue que la cible reste intacte et marque `oversized_table_row=true` ;
  elle peut donc dépasser la taille cible. Si SA-44 n'a pas fourni de cellules,
  le texte du bloc tableau est gardé en un seul chunk, sans inventer de structure.
- Les indices des blocs source suivent l'ordre SA-44. Les pages connues sont
  exposées dans les métadonnées ; `page_number` n'est fixé que si le chunk
  correspond à une seule page PDF. Pour DOCX, il reste `null`, car SA-44 ne
  dispose pas d'une pagination fiable. Un chunk traversant plusieurs pages PDF
  a également `page_number=null` et conserve `source_page_start/end`.
- `paragraph_group_char_start/end` sont les offsets dans le texte normalisé du
  groupe de paragraphes SA-45, pas des offsets byte/page absolus dans le fichier.
- Le texte conserve le français, l'arabe et les contenus mixtes en Unicode ;
  aucune normalisation linguistique ou traduction n'est appliquée.

Ces paramètres sont initiaux et doivent être évalués sur les documents réels
avec SA-53. La taille en caractères n'est pas une limite exacte de tokens.

## Identifiants déterministes

L'identifiant est un UUIDv5 calculé à partir de l'identité source, de l'empreinte
SHA-256 du résultat d'extraction canonique, de la version et des paramètres du
découpeur, puis de l'index du chunk. Le même contenu et les mêmes paramètres
produisent les mêmes identifiants ; changer le contenu, la version ou la taille/
l'overlap produit un nouvel ensemble d'identifiants.

L'identité source utilise `document_id` lorsqu'il existe. Le paramètre facultatif
`source_key` permet de distinguer des objets de stockage différents lorsque
SA-44 n'a pas reçu de `document_id`. Sans les deux, le repli est fondé sur le nom
du fichier et l'empreinte du contenu. Deux copies strictement identiques portant
le même nom sont alors indiscernables : les appels destinés à une indexation
persistante doivent fournir `document_id` ou `source_key`.

La stratégie d'upsert et le retrait d'anciens chunks lors d'une réindexation
relèvent du contrat de persistance SA-46, pas de ce package.

## Embeddings

`EmbeddingProvider` expose `provider_id`, `model_id`, `dimension` et
`embed_documents(texts)`. `embed_chunks()` conserve l'ordre des chunks et associe
chaque vecteur à son `chunk_id`. Il rejette les lots de longueur incorrecte, les
dimensions incohérentes, les valeurs non numériques/non finies et les erreurs
du fournisseur avec des exceptions génériques sans détail sensible.

`MockEmbeddingProvider` génère des vecteurs pseudo-déterministes à partir du
texte. Il sert uniquement aux tests de contrat et **n'est pas destiné à la
recherche sémantique en production**. Aucun fournisseur réel, secret, modèle ou
dimension fixe n'est configuré. En particulier, la valeur candidate 1536 de
documents antérieurs n'est pas imposée ici.

## Limites et décisions à confirmer

- Le découpage ne fait pas de tokenisation dépendante d'un modèle ; la vraie
  limite de contexte doit être validée après choix du modèle.
- Les tableaux longs dépassent la cible si une rangée ne peut pas être coupée
  sans perte. La politique de pertinence des tableaux doit être évaluée par Amina
  et Roua.
- Les heuristiques et omissions de SA-44 (notamment pagination DOCX, contenu
  flottant et tableaux PDF) restent applicables et sont propagées au lot.
- Avec Manar (SA-46), confirmer la base vectorielle, le modèle réel, sa dimension,
  le schéma des métadonnées, la politique de versions/réindexation et le runtime
  compatible.
- Avec Roua (SA-53), confirmer le format d'entrée, les filtres de recherche, les
  références attendues dans les réponses, le traitement des overlaps et les
  critères de qualité/ranking.
- Amina doit valider des exemples de passages pour le contexte conservé, les
  frontières de section et les tableaux en français/arabe.
