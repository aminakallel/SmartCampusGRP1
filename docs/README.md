# Index Documentation — SmartCampus AI (`docs/`)

## 1. Architecture, Contrats & Modèles de Données

| Document | Tâche | Contenu |
| :--- | :---: | :--- |
| [ARCHITECTURE.md](ARCHITECTURE.md) | SA-4 / Global | Architecture globale, diagrammes Mermaid, flux API/Agents/Ollama, sécurité. |
| [SA-3_acteurs_et_processus.md](SA-3_acteurs_et_processus.md) | SA-3 | Acteurs métiers (Visiteur, Candidat, Admin) et workflow global. |
| [SA-5_contrat_api.md](SA-5_contrat_api.md) | SA-5 | Spécification des endpoints REST `/api/v1`, formats JSON et matrice RBAC. |
| [api-catalogue.md](api-catalogue.md) | SA-21 | Contrat détaillé des endpoints publics du catalogue. |
| [SA-13_modele_utilisateurs.md](SA-13_modele_utilisateurs.md) | SA-13 | Modèle ER/MLD des comptes utilisateurs, profils et sessions visiteur. |
| [SA-14_modele_donnees.md](SA-14_modele_donnees.md) | SA-14 | Modèle ER/MLD des dossiers de préinscription, QCM adaptatif et entretiens. |
| [SA-29_contrat_rattachement.md](SA-29_contrat_rattachement.md) | SA-29 | Contrat et scénario du rattachement session visiteur $\rightarrow$ compte. |
| [SCHEMA_MAPPING_PROPOSAL.md](SCHEMA_MAPPING_PROPOSAL.md) | SA-12 / SA-14 | Proposition d'alignement des schémas SQL inter-équipe. |
| [SA-33_rapport_comparaison_llm.md](SA-33_rapport_comparaison_llm.md) | SA-33 | Benchmark local Ollama (`qwen2.5:0.5b`, `llama3.2:1b`, `qwen2.5:1.5b`). |
| [SA-38_rapport_qa_dialogue.md](SA-38_rapport_qa_dialogue.md) | SA-38 | Cahier de recette QA dialogue (`QA-01` à `QA-08`) et anomalies. |

## 2. Rapports QA & Audits (`docs/qa/`)

| Document | Périmètre |
| :--- | :--- |
| [qa/SPRINT1_AUDIT_REPORT.md](qa/SPRINT1_AUDIT_REPORT.md) | Audit technique Sprint 1 (SA-7, SA-9, SA-16, SA-18, SA-22). |
| [qa/SPRINT1_DELIVERY_REPORT.md](qa/SPRINT1_DELIVERY_REPORT.md) | Rapport de livraison Sprint 1 Backend & Base de données. |
| [qa/QA_REPORT.md](qa/QA_REPORT.md) | Synthèse QA Backend initiale. |
| [qa/QA_SA14_AMINA.md](qa/QA_SA14_AMINA.md) | Audit statique du modèle SQL SA-14. |
| [qa/QA_SA16_REPORT.md](qa/QA_SA16_REPORT.md) | Rapport QA PostgreSQL (SA-16). |
| [qa/QA_SA18_REPORT.md](qa/QA_SA18_REPORT.md) | Rapport QA données initiales / seeders (SA-18). |
| [qa/QA_SA22_REPORT.md](qa/QA_SA22_REPORT.md) | Rapport QA fiabilité API & intégration catalogue PostgreSQL (SA-22). |
| [qa/CONTRACT_TEST_PLAN.md](qa/CONTRACT_TEST_PLAN.md) | Plan de tests de contrat Backend. |
