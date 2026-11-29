import json
import sys
import time
import requests
from pathlib import Path

OLLAMA_URL = "http://localhost:11434/api/chat"
DATASET_PATH = Path("agents/evaluation/SA-32_dataset_evaluation_llm.json")
RESULTS_DIR = Path("agents/evaluation/results_ollama")
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

SYSTEM_PROMPT = """Tu es l'assistant officiel d'orientation universitaire de SmartCampus AI pour l'IIT (Institut International de Technologie) et l'ISB (International School of Business) à Sfax.
Règles strictes :
1. Réponds dans la même langue que le candidat (Français, Dialecte tunisien ou Arabizi).
2. Base-toi uniquement sur les formations de l'IIT (Cycle Préparatoire Intégré, Cycle Ingénieur, Licences) et de l'ISB (Licences et Masters en Gestion/Business).
3. N'invente jamais de frais, de dates ou de filières non confirmées.
4. Si la demande est ambiguë, pose 2 questions courtes pour clarifier son Bac et ses objectifs.
5. Si la question est hors sujet, recentre poliment sur l'orientation universitaire."""

def extract_scenarios(raw_data) -> list[dict]:
    """Extrait automatiquement la liste des scénarios quelle que soit la structure du JSON SA-32."""
    if isinstance(raw_data, list):
        return raw_data

    if isinstance(raw_data, dict):
        scenarios = []
        # Cas 1 : une clé principale contient la liste (ex: "questions", "scenarios", "dataset", "items")
        for key in ["questions", "scenarios", "dataset", "items", "evaluation_dataset", "tests"]:
            if key in raw_data and isinstance(raw_data[key], list):
                return raw_data[key]

        # Cas 2 : les scénarios sont regroupés par catégories (ex: {"francais": [...], "arabizi": [...]})
        for key, value in raw_data.items():
            if isinstance(value, list) and len(value) > 0 and isinstance(value[0], dict):
                for entry in value:
                    if "category" not in entry and "language" not in entry:
                        entry["group_key"] = key
                    scenarios.append(entry)
        if scenarios:
            return scenarios

    raise ValueError("Structure JSON non reconnue dans SA-32_dataset_evaluation_llm.json")

def query_ollama(model: str, messages: list[dict]) -> dict:
    payload = {
        "model": model,
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": 0.2,
            "top_p": 0.9,
            "seed": 42,
            "num_predict": 350
        }
    }
    start = time.perf_counter()
    response = requests.post(OLLAMA_URL, json=payload, timeout=180)
    response.raise_for_status()
    latency_ms = round((time.perf_counter() - start) * 1000, 2)
    data = response.json()

    eval_count = data.get("eval_count", 0)
    eval_ns = data.get("eval_duration", 1)
    tokens_per_sec = round(eval_count / (eval_ns / 1e9), 2) if eval_ns > 0 else 0.0

    return {
        "reply": data["message"]["content"],
        "latency_ms": latency_ms,
        "tokens_per_sec": tokens_per_sec
    }

def evaluate_single_model(model: str):
    if not DATASET_PATH.exists():
        print(f"[ERREUR] Fichier introuvable : {DATASET_PATH}")
        sys.exit(1)

    raw_data = json.loads(DATASET_PATH.read_text(encoding="utf-8-sig"))
    dataset = extract_scenarios(raw_data)

    print(f"\n==========================================")
    print(f"Démarrage du benchmark pour : {model}")
    print(f"Nombre de scénarios détectés : {len(dataset)}")
    print(f"==========================================")

    print("Chargement du modèle en mémoire (warm-up)...")
    query_ollama(model, [{"role": "user", "content": "Bonjour"}])

    logs = []
    total_latency = 0.0
    total_tps = 0.0
    total_turns = 0

    for idx_scen, item in enumerate(dataset, start=1):
        messages = [{"role": "system", "content": SYSTEM_PROMPT}]

        # Détecte si le scénario est multi-tours (liste) ou mono-tour (question directe)
        raw_turns = item.get("turns") or item.get("conversation") or item.get("messages")
        if isinstance(raw_turns, list):
            turns = raw_turns
        else:
            single_q = (
                item.get("user_input")
                or item.get("question")
                or item.get("prompt")
                or item.get("input")
                or item.get("text")
                or ""
            )
            turns = [{"turn": 1, "user_input": single_q}]

        turn_results = []
        for idx, t in enumerate(turns, start=1):
            if isinstance(t, str):
                user_text = t
                expected_intent = item.get("expected_intent") or item.get("intent")
                expected_elements = item.get("expected_elements") or item.get("expected_key_facts")
            else:
                user_text = (
                    t.get("user_input")
                    or t.get("question")
                    or t.get("user")
                    or t.get("input")
                    or t.get("content")
                    or ""
                )
                expected_intent = t.get("expected_intent") or t.get("intent") or item.get("expected_intent")
                expected_elements = t.get("expected_key_facts") or t.get("expected_elements") or item.get("expected_elements")

            if not user_text:
                continue

            messages.append({"role": "user", "content": user_text})
            out = query_ollama(model, messages)
            messages.append({"role": "assistant", "content": out["reply"]})

            total_latency += out["latency_ms"]
            total_tps += out["tokens_per_sec"]
            total_turns += 1

            turn_results.append({
                "turn": idx,
                "user_input": user_text,
                "model_reply": out["reply"],
                "latency_ms": out["latency_ms"],
                "tokens_per_sec": out["tokens_per_sec"],
                "expected_intent": expected_intent,
                "expected_elements": expected_elements
            })

        scen_id = item.get("id") or item.get("scenario_id") or f"SCEN-{idx_scen:02d}"
        logs.append({
            "id": scen_id,
            "language": item.get("language") or item.get("langue") or item.get("group_key", "unknown"),
            "category": item.get("category") or item.get("categorie") or item.get("type", "general"),
            "turns": turn_results
        })
        print(f"  [OK] {scen_id} ({len(turn_results)} tour(s))")

    summary = {
        "model": model,
        "total_scenarios": len(dataset),
        "total_turns": total_turns,
        "avg_latency_ms": round(total_latency / max(total_turns, 1), 2),
        "avg_tokens_per_sec": round(total_tps / max(total_turns, 1), 2),
        "results": logs
    }

    safe_name = model.replace(":", "_").replace(".", "_")
    out_file = RESULTS_DIR / f"results_{safe_name}.json"
    out_file.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\nTerminé pour {model} !")
    print(f"-> Latence moyenne : {summary['avg_latency_ms']} ms")
    print(f"-> Vitesse moyenne : {summary['avg_tokens_per_sec']} tokens/sec")
    print(f"-> Fichier sauvegardé : {out_file}\n")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage : python agents/evaluation/run_ollama_benchmark.py <nom_du_modele>")
        sys.exit(1)

    evaluate_single_model(sys.argv[1])