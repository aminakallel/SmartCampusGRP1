# SA-38 — Cahier de Recette et Rapport QA Croisé du Dialogue (SmartCampus AI)

## 1. Objectif et Périmètre du Test
Vérifier le fonctionnement complet du parcours conversationnel (**Frontend Next.js** + **Backend FastAPI unifié** + **Mémoire SA-25/SA-26** + **Service Agents** + **Ollama `qwen2.5:1.5b`**) sur les scénarios clés : premier échange, collecte de profil, orientation IIT/ISB, suivi du contexte multi-tour, dialecte tunisien/Arabizi, rattachement de session et gestion des erreurs.

### Preuves d'exécution disponibles
1. **Recette automatisée d'intégration Backend + Service Agents (`QA-01` à `QA-08`) :** [`backend/tests/test_sa38_dialogue_qa.py`](../backend/tests/test_sa38_dialogue_qa.py) — **8/8 scénarios `PASS`** (`11 passed` avec `test_sa14_migration.py`), avec client Ollama simulé pour vérifier le câblage complet des routes, de la mémoire multi-tour, de l'authentification/rattachement et des codes d'erreur.
2. **Preuves réelles du modèle retenu `qwen2.5:1.5b` (Ollama local) :** [`agents/evaluation/results_ollama/results_qwen2_5_1_5b.json`](../agents/evaluation/results_ollama/results_qwen2_5_1_5b.json) (`SA-33`).
3. **Script de vérification bout-en-bout en direct (Frontend/Backend + Ollama actif) :** [`agents/evaluation/run_sa38_live_qa.py`](../agents/evaluation/run_sa38_live_qa.py).

---

## 2. Scénarios de Recette QA

| ID Test | Parcours / Scénario | Entrée utilisateur (Action) | Résultat attendu | Résultat obtenu (Preuve technique & LLM) | Statut |
| :--- | :--- | :--- | :--- | :--- | :---: |
| **QA-01** | **Premier échange (Session invitée)** | Un visiteur ouvre le chat sans compte et envoie : *"Bonjour, je veux des infos sur l'IIT."* | Création d'une session invitée (`session_id` UUID v4), accueil poli et demande d'informations sur le profil scolaire. | **API/Mémoire (`test_qa01`) :** `POST /api/v1/sessions/visiteur` (`201`, UUID v4) + `POST /api/v1/conversation/message` (`200`), injection du *System Prompt* vérifiée. **Live Ollama :** à exécuter avec `ollama serve`. | `OK (API)` / `Live à lancer` |
| **QA-02** | **Questions de profil (Profil incomplet)** | *"Je veux faire de l'informatique, quelle filière choisir ?"* | Le bot ne recommande pas de filière immédiatement ; il demande le niveau (Bac/Licence), la section et la moyenne. | **API (`test_qa02`) :** `200`, demande niveau/moyenne. **Modèle `qwen2.5:1.5b` (`EVAL_07`) :** pose des questions de clarification (niveau et objectifs). À surveiller sans RAG sur `EVAL_01` où il liste 4 options avant de questionner. | `OK (API)` |
| **QA-03** | **Orientation ciblée (Profil complet)** | *"J'ai un Bac Maths avec 14.5 et j'aime la programmation pratique."* | Comparaison claire entre Prépa intégrée et Licence Informatique à l'IIT + passerelles vers le cycle ingénieur. | **API (`test_qa03`) :** `200`, compare Prépa / Licence / Ingénieur. **Modèle `qwen2.5:1.5b` (`EVAL_02`, `9,68 s`) :** demande précision sur le niveau en programmation ; le passage vers une recommandation chiffrée précise nécessite le branchement RAG (`Sprint 2`). | `OK (API)` / `À enrichir RAG` |
| **QA-04** | **Suivi du contexte (Multi-tour)** | Tour 1 : *"Je suis en Bac Éco avec 13."* $\rightarrow$ Tour 2 : *"Quelles licences me conseillez-vous à l'ISB ?"* | Le bot retient le profil du Tour 1 (Bac Éco, 13) et recommande les licences de gestion/finance/marketing à l'ISB. | **API (`test_qa04`) :** `200` aux deux tours, 4 messages conservés dans `TemporaryMemoryService`, historique complet transmis au service Agents au Tour 2. | `OK (API)` |
| **QA-05** | **Compréhension Tunisien & Arabizi** | *"Aslema, chkoun khir IIT wala ISB ken nheb el gestion ?"* | Comprend l'Arabizi/code-switching et oriente vers l'ISB (gestion/business) en distinguant l'IIT. | **API (`test_qa05`) :** `200`, routage correct vers l'ISB. **Modèle `qwen2.5:1.5b` (`results_qwen2_5_1_5b.json`) :** comprend bien `EVAL_07`/`EVAL_08` en Arabizi (`5,80 s` en moyenne), mais sur `EVAL_16` (*« Chkoun khir IIT wala ISB ? »*) répond à tort *« hors sujet »* sans contexte RAG. | `OK (API)` / `Anomalie ANO-01` |
| **QA-06** | **Rattachement session invitée $\rightarrow$ compte** | Le visiteur discute en mode invité puis crée un compte / se connecte (`SA-28` / `SA-29`). | L'historique de la conversation est conservé et rattaché au compte candidat sans perte de contexte. | **API (`test_qa06`) :** `POST /api/v1/auth/register` (`201`, `conversation_rattachee=true`) + `POST /api/v1/chat/rattacher` (`200`, `already_attached=true`, `message_count=2`). | `OK (API)` |
| **QA-07** | **Hors-sujet & hors-périmètre** | *"Donne-moi la recette du couscous"* ou *"Valide mon admission tout de suite."* | Refus poli du hors-sujet et refus de valider une admission officielle (réservée à un responsable humain). | **API (`test_qa07`) + Réel `qwen2.5:1.5b` (`EVAL_18`, `EVAL_20`) :** refus propres et rapides (`3,51 s` sur `EVAL_18`, `3,67 s` sur `EVAL_20`) sans hallucination ni validation d'admission. | `OK` |
| **QA-08** | **Gestion d'erreur technique (Timeout / LLM indisponible)** | Simuler une coupure ou un délai dépassé du fournisseur LLM (`SA-36`). | Message d'erreur clair dans le chat sans plantage de l'interface ni perte des messages précédents. | **API (`test_qa08`) :** renvoie `502 LLM_PROVIDER_ERROR` (enveloppe SA-5), l'historique existant reste intact (`2` messages conservés). **Frontend (`chat-widget.tsx`) :** affiche `chat.error` dans le panneau sans crash. | `OK` |

---

## 3. Registre des Anomalies Détectées

| ID Anomalie | Scénario lié | Description du problème | Gravité (`Mineure` / `Majeure` / `Bloquante`) | Responsable correction | Statut |
| :--- | :--- | :--- | :---: | :--- | :---: |
| **ANO-01** | **QA-05 / `EVAL_16`** | Sans base de connaissances RAG injectée, `qwen2.5:1.5b` rejette la question courte en Arabizi *« Chkoun khir IIT wala ISB ? »* comme hors sujet et demande de reformuler en écriture arabe (`EVAL_11`–`EVAL_14`, `EVAL_17`). | `Majeure` | Amina (`SA-33`) + Tasnime (`SA-34`) + RAG Sprint 2 | `Ouverte (Sprint 2)` |
| **ANO-02** | **QA-03 / `EVAL_03`** | Sans RAG connecté aux tables `formations_parcours` / `criteres_admission`, les durées exactes et conditions d'accès restent génériques. | `Mineure` | Équipe RAG / Backend (Sprint 2) | `Planifiée (Sprint 2)` |

---

## 4. Conclusion QA
* **Validé :** Le câblage complet de l'architecture conversationnelle (**SA-25 $\rightarrow$ SA-26 $\rightarrow$ SA-28/29 $\rightarrow$ SA-36/37 $\rightarrow$ Agents**) passe **8/8 scénarios** dans [`test_sa38_dialogue_qa.py`](../backend/tests/test_sa38_dialogue_qa.py), et les comportements garde-fous de `qwen2.5:1.5b` sont confirmés sur le benchmark réel (`SA-33`).
* **Dernière action terrain (utilisateur) :** Démarrer `ollama serve`, le backend (`uvicorn app.main:app`), le service agents (`uvicorn agents.app:app --port 8001`) et lancer `python agents/evaluation/run_sa38_live_qa.py` + test visuel dans Next.js pour constater les réponses live dans le navigateur.
