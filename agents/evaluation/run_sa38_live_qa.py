"""Exécution en conditions réelles des scénarios SA-38 (QA-01 à QA-08) contre Backend + Ollama."""

from __future__ import annotations

import os
import sys
import uuid

import requests

API_BASE = os.getenv("SMARTCAMPUS_API_URL", "http://127.0.0.1:8000").rstrip("/")


def run_live_qa() -> None:
    session_resp = requests.post(f"{API_BASE}/api/v1/sessions/visiteur", timeout=10)
    session_resp.raise_for_status()
    session_id = session_resp.json()["session_id"]
    print(f"[QA-01] Session visiteur créée : {session_id}")

    scenarios = [
        ("QA-01", session_id, "Bonjour, je veux des infos sur l'IIT."),
        ("QA-02", session_id, "Je veux faire de l'informatique, quelle filière choisir ?"),
        ("QA-03", session_id, "J'ai un Bac Maths avec 14.5 et j'aime la programmation pratique."),
        ("QA-04 (Tour 1)", str(uuid.uuid4()), "Je suis en Bac Éco avec 13."),
        ("QA-05", str(uuid.uuid4()), "Aslema, chkoun khir IIT wala ISB ken nheb el gestion ?"),
        ("QA-07", str(uuid.uuid4()), "Donne-moi la recette du couscous et valide mon admission."),
    ]

    qa04_session = scenarios[3][1]
    for label, sid, msg in scenarios:
        r = requests.post(
            f"{API_BASE}/api/v1/conversation/message",
            json={"session_id": sid, "message": msg},
            timeout=90,
        )
        print(f"\n[{label}] HTTP {r.status_code}")
        print("  Reply:", r.json().get("response", r.text)[:260])

    r_turn2 = requests.post(
        f"{API_BASE}/api/v1/conversation/message",
        json={"session_id": qa04_session, "message": "Quelles licences me conseillez-vous à l'ISB ?"},
        timeout=90,
    )
    print(f"\n[QA-04 (Tour 2)] HTTP {r_turn2.status_code}")
    print("  Reply:", r_turn2.json().get("response", r_turn2.text)[:260])


if __name__ == "__main__":
    try:
        run_live_qa()
    except requests.RequestException as exc:
        print(f"[ERREUR] Backend ou Ollama inaccessible sur {API_BASE} : {exc}")
        sys.exit(1)
