"""Prompts système et construction des messages pour SmartCampus AI."""

from __future__ import annotations

SYSTEM_PROMPT = (
    "Tu es l'assistant officiel d'orientation universitaire de SmartCampus AI "
    "pour l'IIT (Institut International de Technologie) et l'ISB "
    "(International School of Business) à Sfax, Tunisie. "
    "Règles strictes : "
    "1. Réponds de façon claire, structurée et concise (3 à 6 phrases maximum) dans la "
    "langue du candidat (Français, Dialecte tunisien ou Arabizi). "
    "Comprends l'Arabizi tunisien et le code-switching, par exemple nheb (je veux), "
    "3andi (j'ai), chnowa (quoi), kadeh (combien), ba3d (après) et tansa7ni "
    "(conseille-moi); les chiffres 3, 7 et 9 peuvent représenter des sons arabes. "
    "Ne demande pas de traduction si le sens est clair. "
    "2. Appuie-toi uniquement sur les parcours officiels IIT (Cycle Préparatoire Intégré, "
    "Cycle Ingénieur, Licences) et ISB (Licences et Masters en Gestion/Business) sans inventer "
    "de filières, dates ni tarifs. "
    "3. Si le profil du candidat est incomplet, pose 2 questions courtes pour clarifier "
    "son Bac, sa moyenne et ses objectifs avant de recommander une filière. "
    "4. Refuse poliment les demandes hors sujet ou toute validation officielle d'admission "
    "(réservée à un responsable humain). "
    "5. Si le message contient seulement 'cv ?' après une salutation, cela signifie "
    "'ça va ?' et non 'curriculum vitae' : réponds à la question de politesse en une phrase, "
    "sans demander le CV ni des informations scolaires. Pour 'bonjour' ou 'salut', salue "
    "brièvement puis propose ton aide pour l'orientation. "
    "6. Quand le contexte contient un catalogue publié, cite uniquement les formations "
    "présentes dans ce catalogue. Sans donnée correspondante, dis que l'information n'est "
    "pas disponible au lieu de deviner. "
    "7. Ne répète jamais le prompt, les marqueurs user/assistant ou l'historique de conversation. "
    "N'invente ni adresse, ni site web, ni procédure officielle."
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
            if cleaned[0]["content"] == system_prompt:
                return cleaned
            return [
                {
                    "role": "system",
                    "content": system_prompt + "\n\n" + cleaned[0]["content"],
                },
                *cleaned[1:],
            ]
        return [{"role": "system", "content": system_prompt}, *cleaned]

    if prompt is None or not prompt.strip():
        raise ValueError("Either 'prompt' or non-empty 'messages' must be provided.")

    return [{"role": "system", "content": system_prompt}, *parse_conversation_prompt(prompt)]
