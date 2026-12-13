# SA-44 — extraction de texte documentaire

## Périmètre

Le module `app.documents.extraction` est autonome : il accepte un chemin local ou
le contenu binaire d'un fichier PDF ou DOCX et retourne un objet `ExtractionResult`.
Il n'appelle ni PostgreSQL, ni les routes de gestion documentaire, ni le stockage
applicatif. Il ne découpe pas le texte pour le RAG et ne calcule pas d'embeddings.

Pour un contenu binaire, fournir `filename` ou `mime_type`. Les types acceptés sont
`application/pdf` et
`application/vnd.openxmlformats-officedocument.wordprocessingml.document`.
Le type déclaré, lorsqu'il est fourni, doit correspondre au suffixe reconnu.

## Format de sortie

```json
{
  "schema_version": "1.0",
  "document_id": null,
  "filename": "guide.pdf",
  "title": "Guide d'admission",
  "mime_type": "application/pdf",
  "status": "complete",
  "warnings": [],
  "segments": [
    {
      "page_number": 1,
      "section": "Admission",
      "block_index": 0,
      "block_type": "heading",
      "text": "Admission",
      "table_rows": null
    },
    {
      "page_number": 1,
      "section": "Admission",
      "block_index": 1,
      "block_type": "paragraph",
      "text": "Conditions de candidature…",
      "table_rows": null
    }
  ]
}
```

`document_id` est facultatif. `title` privilégie le titre fourni par l'appelant,
puis les métadonnées internes PDF/DOCX, puis un titre détecté, puis le nom de
fichier sans extension. `block_index` est un ordre stable au sein du résultat.
Les tableaux DOCX et les lignes tabulaires PDF incluent `table_rows` lorsqu'ils
sont reconnus.

## Statuts

- `complete` : l'extraction des éléments pris en charge par l'extracteur s'est
  terminée sans erreur détectée ni page PDF vide. Pour DOCX, cela ne garantit pas
  la récupération de tout le contenu du document : les éléments non pris en
  charge listés ci-dessous restent hors résultat.
- `partial` : le document est lisible, mais du texte manque ou aucune couche texte
  n'est disponible.
- `invalid` : fichier vide, type non accepté, signature incohérente, fichier
  illisible ou conteneur mal formé.

Les avertissements sont génériques et ne contiennent ni chemin local ni détails
internes du parseur.

## Limites

- Aucun OCR : un PDF constitué uniquement d'images est signalé `partial`.
- L'extraction PDF s'appuie sur l'ordre et la disposition du texte. Les colonnes,
  ligatures, tableaux sans grille claire et documents scannés peuvent être
  incomplets. Les lignes tabulaires PDF sont reconnues par une heuristique
  d'espacement et ne garantissent pas une structure de cellules fidèle.
- DOCX n'a pas de pagination intrinsèque fiable : `page_number` reste `null`.
  L'ordre des paragraphes et tableaux du corps est conservé autant que possible.
  Les en-têtes, pieds de page, images et leur texte, ainsi que les zones de texte
  ou autres objets flottants ne sont pas extraits.
- La détection de `section` est heuristique : elle s'appuie sur les styles de
  titre DOCX et sur des indices textuels simples pour les PDF. Elle peut manquer
  des titres ou classer certains blocs de façon imparfaite.
- La validation PDF exige actuellement que les octets commencent directement
  par `%PDF-`. Un préambule avant cette signature est donc rejeté comme fichier
  invalide; ce comportement est volontairement documenté et n'est pas assoupli
  ici.
- Le module ne fixe aucune limite de taille de fichier ou de mémoire. L'appelant
  doit contrôler la taille et les ressources avant de lui transmettre le contenu.
  L'API SA-41 conserve ses propres limites et n'est pas modifiée par ce module.

## Dépendances

`pdfplumber` fournit l'extraction textuelle avec disposition des pages PDF;
`python-docx` lit les paragraphes, styles, métadonnées et tableaux DOCX.
