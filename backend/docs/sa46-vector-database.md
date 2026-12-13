# SA-46 — Base vectorielle documentaire

## Schéma

La migration additive `0008_sa46_vector_chunks.sql` crée `public.document_chunks`
et active `vector`. Chaque chunk conserve son UUID SA-45, le document SA-41,
la version du fichier, son index, le texte, les pages, la section, le nom du
modèle, le JSONB SA-45 et un vecteur de 768 dimensions. La suppression d'un
document supprime ses chunks via la clé étrangère. L'index B-tree sert au filtre
document/version et le GIN sert aux filtres JSONB. Aucun index ANN n'est créé :
la recherche reste exacte.

Le repository attend une `Session` SQLAlchemy déjà ouverte. `replace_document`
supprime les versions indexées précédentes puis insère le nouveau lot dans la
même transaction; un échec annule les deux opérations. Les suppressions sont
disponibles séparément. `search` accepte un vecteur de requête, un filtre
document facultatif, un filtre JSONB facultatif et une limite jusqu'à 100. La
distance retournée est la cosine distance PostgreSQL `embedding <=> query`.

## Embeddings E5

`E5EmbeddingProvider` implémente l'interface `EmbeddingProvider` de SA-45 pour
les documents et expose `embed_queries` pour les requêtes. Le tokenizer et le
modèle Transformers ne sont chargés qu'à leur première utilisation. Chaque
entrée reçoit le préfixe `passage:` ou `query:` avant tokenisation. Un passage
de plus de 512 tokens lève `ChunkTooLongError` avant le chargement du modèle et
n'est ni tronqué ni redécoupé. `embed_chunks` valide le cardinal, les 768
dimensions et la finitude numérique des vecteurs.

Les dépendances Transformers et PyTorch sont installées avec les dépendances du
backend, mais aucun modèle n'est téléchargé à la construction de l'image ou lors
des tests unitaires.

## Validation

Les tests unitaires emploient des fournisseurs/tokenizers fictifs et des doubles
de session SQL. Aucun test PostgreSQL d'intégration n'est ajouté tant que la base
jetable pgvector au port `55433`, nommée `smartcampus_test`, n'est pas explicitement
configurée et vérifiée. Ne jamais réutiliser `DATABASE_URL` ou la base de
développement pour ces tests.
