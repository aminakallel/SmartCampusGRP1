"""Sécurité temporaire pour SA-20 (désactivée automatiquement en production).

Le rôle est lu dans l'en-tête X-Role (visiteur, candidat, admin) uniquement hors production.
En production, seule l'authentification JWT (SA-28) doit être utilisée.
"""

from fastapi import Depends, Header

from app.core.config import get_settings
from app.core.errors import AppError


def get_current_role(x_role: str | None = Header(default=None)) -> str:
    if x_role is not None and get_settings().environment.lower() == "production":
        raise AppError(403, "FORBIDDEN", "En-tête X-Role interdit en production")
    return x_role or "visiteur"


def require_admin(role: str = Depends(get_current_role)) -> None:
    if role != "admin":
        raise AppError(403, "FORBIDDEN", "Accès refusé : rôle admin requis")
