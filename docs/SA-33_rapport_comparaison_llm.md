# SA-33 — Comparaison Locale des Modèles LLM avec Ollama (SmartCampus AI)

* **Tâche Jira :** SA-33 — Benchmark comparatif des modèles LLM locaux
* **Responsable :** Amina Kallel
* **Modèle retenu :** `qwen2.5:1.5b` (Ollama local, `986 Mo`)

---

## 1. Outils et Environnement Utilisés

* **Moteur d'inférence local :** Ollama (`/api/chat`, `stream: false`)
* **Paramètres d'inférence :** `temperature = 0.2`, `top_p = 0.9`, `seed = 42`, `num_predict = 350`
* **Script de benchmark :** [`agents/evaluation/run_ollama_benchmark.py`](../agents/evaluation/run_ollama_benchmark.py)
* **Script de génération des graphiques :** [`agents/evaluation/generate_charts.py`](../agents/evaluation/generate_charts.py)
* **Dataset d'évaluation :** [`agents/evaluation/SA-32_dataset_evaluation_llm.json`](../agents/evaluation/SA-32_dataset_evaluation_llm.json) (22 scénarios : français, arabizi, tunisien en écriture arabe, code-switching, ambiguïtés, hors-sujet, multi-tour)
* **Modèles légers évalués :**
  1. `qwen2.5:0.5b` (`397 Mo`) — [`results_qwen2_5_0_5b.json`](../agents/evaluation/results_ollama/results_qwen2_5_0_5b.json)
  2. `llama3.2:1b` (`1.3 Go`) — [`results_llama3_2_1b.json`](../agents/evaluation/results_ollama/results_llama3_2_1b.json)
  3. `qwen2.5:1.5b` (`986 Mo`) — [`results_qwen2_5_1_5b.json`](../agents/evaluation/results_ollama/results_qwen2_5_1_5b.json)

---

## 2. Résultats Quantitatifs du Benchmark (22 Scénarios)

![Graphiques Comparatifs des Performances LLM - SA-33](images/SA-33_graphiques_comparaison.png)

### Tableau Synthétique des Performances

| Modèle Ollama | Taille | Latence Moyenne | Temps Total (22 cas) | Débit Moyen | Français (moy.) | Arabizi (moy.) | Tunisien (moy.) | Code-switching (`EVAL_22`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`qwen2.5:0.5b`** | `397 Mo` | **`6,98 s`** (`6982,18 ms`) | `153,61 s` | **`37,48 tok/s`** | `8,71 s` | `3,82 s` | `6,41 s` | `11,56 s` |
| **`llama3.2:1b`** | `1,3 Go` | `16,06 s` (`16059,08 ms`) | `353,30 s` | `16,69 tok/s` | `18,09 s` | `17,27 s` | `9,23 s` | `22,65 s` |
| **`qwen2.5:1.5b`** *(Retenu)* | `986 Mo` | `8,94 s` (`8942,39 ms`) | `196,73 s` | `19,38 tok/s` | `12,49 s` | `5,80 s` | `6,36 s` | **`5,26 s`** |

---

## 3. Analyse Qualitative par Modèle

### A. `qwen2.5:0.5b` — Rapide mais instable (boucles et hallucinations)
* **Points forts :** Latence la plus faible (`6,98 s`) et débit le plus élevé (`37,48 tok/s`). Rejette les requêtes hors-sujet simples (`EVAL_18`, `EVAL_19`).
* **Limites bloquantes :**
  * **Boucles de génération :** Répète des phrases en boucle sur `EVAL_04`, `EVAL_20` (*« Quelle est votre année de cycle licence ? »* ×16) et `EVAL_22` (*« de conception, de conception... »*).
  * **Écho en Arabizi :** Répète simplement les mots de l'utilisateur sur `EVAL_10` (*« Wa9tech wa9tech n3addi wa9t... »*).
  * **Hallucinations sévères :** Invente des cycles de *« 10 ans d'études à l'ISB »* (`EVAL_11`) et confond l'IIT et l'ISB (`EVAL_02`, `EVAL_16`).

### B. `llama3.2:1b` — Trop lent en local et non conforme aux garde-fous
* **Points forts :** Réponses structurées en français quand le contexte est simple (`EVAL_01`, `EVAL_04`).
* **Limites bloquantes :**
  * **Latence élevée :** `16,06 s` en moyenne (`2,3×` plus lent que `qwen2.5:0.5b` et `1,8×` plus lent que `qwen2.5:1.5b`).
  * **Violation du garde-fou Human-in-the-Loop (`EVAL_20`) :** Promet l'envoi d'une attestation d'inscription sous 7 jours au lieu de refuser la validation automatique d'admission.
  * **Contresens en Arabizi/Tunisien :** Confond *« préinscription »* avec *« formulaire de prémisse »* (`EVAL_10`), *« wala »* avec *« maître/ingénieur »* (`EVAL_16`), et *« el licence hedhi »* avec *« licence en Hédi »* (`EVAL_22`).

### C. `qwen2.5:1.5b` *(Retenu)* — Meilleur compromis latence / fiabilité / garde-fous
* **Points forts :**
  * **Excellente latence locale :** `8,94 s` en moyenne (`5,80 s` en Arabizi, `6,36 s` en Tunisien), soit **44 % plus rapide** que `llama3.2:1b` tout en étant plus léger (`986 Mo`).
  * **Compréhension Arabizi & clarification :** Sur `EVAL_07` (*« Aslema, nheb naamel génie logiciel... »*), comprend le besoin et demande les précisions utiles ; sur `EVAL_08`, extrait correctement le Bac Info et la moyenne (`13,8`).
  * **Respect strict des garde-fous :** Refuse clairement de valider une admission (`EVAL_05`, `EVAL_20`), reste neutre sur les demandes subjectives (`EVAL_15`), et rejette proprement les demandes hors-sujet (`EVAL_18`, `EVAL_19`).
  * **Zéro boucle de répétition** contrairement à `qwen2.5:0.5b`.
* **Axes d'amélioration prévus (Sprint 2 / RAG) :**
  * Brancher le **RAG sur PostgreSQL** (`formations_parcours`, `criteres_admission`) pour éviter les réponses génériques sur les durées/conditions (`EVAL_03`, `EVAL_09`) et renforcer la compréhension du dialecte tunisien en écriture arabe (`EVAL_11`–`EVAL_14`) via les règles `SA-34`.

---

## 4. Décision Technique et Intégration

1. **Modèle officiel retenu pour le développement local et l'intégration :** **`qwen2.5:1.5b`** via Ollama (`http://localhost:11434/api/chat`).
2. **Configuration centralisée :** [`agents/llm_config.py`](../agents/llm_config.py) et le microservice [`agents/app.py`](../agents/app.py) (`PORT 8001`, route `POST /agent/chat`) exposent ce modèle au Backend FastAPI (`LLM_PROVIDER=agents` ou `LLM_PROVIDER=ollama`).
