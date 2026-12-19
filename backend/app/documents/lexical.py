"""Shared normalization for Latin-script lexical search queries."""

from __future__ import annotations

import unicodedata


def normalize_arabizi_query(text: str) -> str:
    """Fold accents and punctuation while preserving ambiguous Arabizi digits.

    This deliberately does not transliterate digits such as 3, 7, or 9. They
    remain part of their original token, and PostgreSQL's ``simple`` parser
    indexes the corresponding source text through the same accent folding.
    """
    if not isinstance(text, str):
        raise TypeError("query must be a string")
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    folded = "".join(
        character
        for character in decomposed
        if not unicodedata.category(character).startswith("M")
    )
    folded = folded.translate(
        str.maketrans(
            {"œ": "oe", "æ": "ae", "ø": "o", "ł": "l", "ß": "ss"}
        )
    )
    normalized = "".join(
        character
        if character.isascii() and character.isalnum()
        else " "
        for character in folded
    )
    return " ".join(normalized.split())
