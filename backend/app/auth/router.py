"""SA-28 authentication and admin-management endpoints."""

from __future__ import annotations

import logging
import secrets
import smtplib

from fastapi import APIRouter, Depends, HTTPException, status

from app.auth.dependencies import get_current_user, require_admin
from app.auth.mailer import send_password_reset_email
from app.auth.schemas import (
    AdminOverviewResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    MessageResponse,
    RegisterRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserPublic,
)
from app.auth.security import create_access_token
from app.auth.store import AuthStore, get_user_store
from app.core.config import Settings, get_settings

router = APIRouter(prefix="/api/v1/auth", tags=["Authentification"])


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Connexion utilisateur ou administrateur",
    responses={401: {"description": "Identifiants invalides ou compte inactif"}},
)
def login(
    payload: LoginRequest,
    store: AuthStore = Depends(get_user_store),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    user, reason = store.authenticate_status(payload.email, payload.password)
    if reason == "not_found":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Aucun compte n’a encore été créé avec cette adresse e-mail.",
        )
    if reason == "inactive":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Ce compte est désactivé.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Mot de passe incorrect.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = create_access_token(user, settings=settings)
    return TokenResponse(access_token=token, user=user)


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Inscription d'un nouveau candidat",
    responses={409: {"description": "Adresse e-mail déjà utilisée"}},
)
def register(
    payload: RegisterRequest,
    store: AuthStore = Depends(get_user_store),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    user = store.register_candidate(payload)
    token = create_access_token(user, settings=settings)
    return TokenResponse(
        access_token=token,
        user=user,
        conversation_rattachee=payload.session_id is not None,
    )


@router.get(
    "/me",
    response_model=UserPublic,
    summary="Profil du compte connecté",
    responses={401: {"description": "Non authentifié"}},
)
def get_me(current_user: UserPublic = Depends(get_current_user)) -> UserPublic:
    return current_user


@router.post(
    "/change-password",
    response_model=MessageResponse,
    summary="Changer le mot de passe du compte connecté",
    responses={
        401: {"description": "Authentification requise ou mot de passe actuel incorrect"},
    },
)
def change_password(
    payload: ChangePasswordRequest,
    current_user: UserPublic = Depends(get_current_user),
    store: AuthStore = Depends(get_user_store),
) -> MessageResponse:
    if not store.change_password(
        current_user.id, payload.current_password, payload.new_password
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Le mot de passe actuel est incorrect.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return MessageResponse(message="Votre mot de passe a été modifié avec succès.")


@router.get(
    "/admin/overview",
    response_model=AdminOverviewResponse,
    summary="Vérification et synthèse réservées à l'administrateur",
    responses={
        401: {"description": "Non authentifié"},
        403: {"description": "Rôle administrateur requis"},
    },
)
def admin_overview(
    admin: UserPublic = Depends(require_admin),
    store: AuthStore = Depends(get_user_store),
    settings: Settings = Depends(get_settings),
) -> AdminOverviewResponse:
    total, admins, candidates = store.get_counts()
    return AdminOverviewResponse(
        admin=admin,
        store=settings.auth_user_store,  # type: ignore[arg-type]
        total_users=total,
        total_admins=admins,
        total_candidates=candidates,
    )


@router.get(
    "/admin/users",
    response_model=list[UserPublic],
    summary="Lister les comptes utilisateurs (admin uniquement)",
    responses={
        401: {"description": "Non authentifié"},
        403: {"description": "Rôle administrateur requis"},
    },
)
def admin_list_users(
    _admin: UserPublic = Depends(require_admin),
    store: AuthStore = Depends(get_user_store),
) -> list[UserPublic]:
    return store.list_users()


@router.post(
    "/forgot-password",
    response_model=ForgotPasswordResponse,
    summary="Générer un nouveau mot de passe fonctionnel et l'envoyer par e-mail",
    responses={404: {"description": "Aucun compte trouvé pour cette adresse e-mail"}},
)
def forgot_password(
    payload: ForgotPasswordRequest,
    store: AuthStore = Depends(get_user_store),
    settings: Settings = Depends(get_settings),
) -> ForgotPasswordResponse:
    created = store.create_password_reset_token(
        payload.email,
        settings.password_reset_expire_minutes,
    )
    if created is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Aucun compte n’a encore été créé avec cette adresse e-mail. Veuillez d’abord vous inscrire.",
        )

    user, raw_token = created
    temp_password = f"Smart-{secrets.token_urlsafe(9)}"
    reset_url = (
        f"{settings.frontend_base_url.rstrip('/')}"
        f"/reinitialiser-mot-de-passe#token={raw_token}"
    )

    email_sent = False
    dev_reset_url: str | None = None
    try:
        email_sent = send_password_reset_email(
            to_email=user.email,
            recipient_name=f"{user.prenom} {user.nom}".strip(),
            reset_url=reset_url,
            expire_minutes=settings.password_reset_expire_minutes,
            settings=settings,
            temp_password=temp_password,
        )
    except (smtplib.SMTPException, OSError) as exc:
        logging.getLogger(__name__).error(
            "SMTP send error (%s)", type(exc).__name__
        )
        if settings.environment.lower() == "development":
            dev_reset_url = reset_url
        else:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Service d’envoi d’e-mail temporairement indisponible.",
            ) from None

    if email_sent:
        store.set_password(user.id, temp_password)
    elif settings.environment.lower() == "development":
        dev_reset_url = reset_url
    else:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service d’envoi d’e-mail non configuré.",
        )

    return ForgotPasswordResponse(
        message=(
            "Un nouveau mot de passe fonctionnel vient d’être envoyé par e-mail "
            "(il remplace l’ancien)."
            if email_sent
            else "Aucun serveur SMTP actif : utilisez le lien local ci-dessous pour définir un nouveau mot de passe."
        ),
        dev_reset_url=dev_reset_url,
    )


@router.post(
    "/reset-password",
    response_model=MessageResponse,
    summary="Réinitialiser le mot de passe via le jeton reçu par e-mail",
    responses={400: {"description": "Jeton invalide ou expiré"}},
)
def reset_password(
    payload: ResetPasswordRequest,
    store: AuthStore = Depends(get_user_store),
) -> MessageResponse:
    updated = store.consume_password_reset_token(payload.token, payload.new_password)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Lien de réinitialisation invalide ou expiré.",
        )
    return MessageResponse(message="Votre mot de passe a été modifié avec succès.")
