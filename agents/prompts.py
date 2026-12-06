"""Prompts système et construction des messages pour SmartCampus AI."""

from __future__ import annotations

SYSTEM_PROMPT = (
    "Tu es l'assistant officiel d'orientation universitaire de SmartCampus AI "
    "pour l'IIT (Institut International de Technologie) et l'ISB "
    "(International School of Business) à Sfax, Tunisie. "
    "Règles strictes : "
    "1. Réponds de façon claire, structurée et concise (3 à 6 phrases maximum) dans la "
    "langue du candidat (Français, Dialecte tunisien ou Arabizi). "
    "2. Appuie-toi uniquement sur les parcours officiels IIT (Cycle Préparatoire Intégré, "
    "Cycle Ingénieur, Licences) et ISB (Licences et Masters en Gestion/Business) sans inventer "
    "de filières, dates ni tarifs. "
    "3. Si le profil du candidat est incomplet, pose 2 questions courtes pour clarifier "
    "son Bac, sa moyenne et ses objectifs avant de recommander une filière. "
    "4. Refuse poliment les demandes hors sujet ou toute validation officielle d'admission "
    "(réservée à un responsable humain)."
)


def parse_conversation_prompt(prompt: str) -> list[dict[str, str]]:
    """Convertit un prompt texte (avec historique éventuel) en messages chat structurés."""
    lines = [line.rstrip() for line in prompt.strip().splitlines() if line.strip()]
    parsed: list[dict[str, str]] = []
    context_notes: list[str] = []

    for line in lines:
        lower = line.lower()
        if lower.startswith("user :"):
            parsed.append({"role": "user", "content": line[6:].strip()})
        elif lower.startswith("assistant :"):
            content = line[11:].strip()
            if content:
                parsed.append({"role": "assistant", "content": content})
        elif lower not in {"historique de la conversation :", "informations temporaires :"}:
            context_notes.append(line)

    if not parsed:
        return [{"role": "user", "content": prompt.strip()}]

    if context_notes:
        parsed.insert(
            0,
            {
                "role": "system",
                "content": "Contexte candidat disponible :\n" + "\n".join(context_notes),
            },
        )
    return parsed


def build_chat_messages(
    *,
    prompt: str | None = None,
    messages: list[dict[str, str]] | None = None,
    system_prompt: str = SYSTEM_PROMPT,
) -> list[dict[str, str]]:
    """Construit la liste complète des messages prête pour l'API Ollama /api/chat."""
    if messages:
        cleaned = [
            {"role": item["role"], "content": item["content"]}
            for item in messages
            if item.get("content", "").strip()
        ]
        if cleaned and cleaned[0]["role"] == "system":
            return cleaned
        return [{"role": "system", "content": system_prompt}, *cleaned]

    if prompt is None or not prompt.strip():
        raise ValueError("Either 'prompt' or non-empty 'messages' must be provided.")

    return [{"role": "system", "content": system_prompt}, *parse_conversation_prompt(prompt)]
