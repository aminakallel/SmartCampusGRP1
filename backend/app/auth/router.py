import logging
import os
import secrets
import smtplib
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import UUID4

from app.api.routes.conversation_attachment import get_conversation_attachment_service
from app.auth.dependencies import (
    get_current_user,
    get_jwt_settings,
    get_password_reset_repository,
    get_user_repository,
    require_admin,
)
from app.auth.models import UserAccount
from app.auth.mailer import send_password_reset_email
from app.auth.postgres_repository import DatabaseUnavailable
from app.auth.repository import (
    DuplicateEmail,
    PasswordResetRepository,
    UserRepository,
)
from app.auth.schemas import (
    AdminOverviewResponse,
    AuthResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    MessageResponse,
    PublicUser,
    RegisterRequest,
    ResetPasswordRequest,
)
from app.auth.security import JWTSettings, create_access_token
from app.auth.service import AuthService, InvalidCredentials
from app.core.config import Settings, get_settings
from app.services.conversation_attachment import (
    AttachmentError,
    ConversationAttachmentService,
    GuestContextAlreadyClaimed,
    GuestContextNotFound,
)


router = APIRouter(prefix="/api/v1/auth", tags=["authentication"])


def get_auth_service(
    repository: UserRepository = Depends(get_user_repository),
) -> AuthService:
    return AuthService(repository)


def _public_user(user: UserAccount) -> PublicUser:
    return PublicUser(
        id=user.id,
        nom=user.nom,
        prenom=user.prenom,
        email=user.email,
        role=user.role,
        langue_preferee=user.langue_preferee,
    )


def _try_attach_session(
    session_id: UUID4 | None,
    user: UserAccount,
    attachment_service: ConversationAttachmentService,
) -> bool:
    if session_id is None:
        return False
    try:
        attachment_service.attach(UUID(str(session_id)), user.id)
        return True
    except (GuestContextNotFound, GuestContextAlreadyClaimed, AttachmentError):
        # Account creation/login succeeds even if the visitor session is no
        # longer attachable; the response reports the failed attachment.
        return False


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(
    data: RegisterRequest,
    auth_service: AuthService = Depends(get_auth_service),
    settings: JWTSettings = Depends(get_jwt_settings),
    attachment_service: ConversationAttachmentService = Depends(
        get_conversation_attachment_service
    ),
) -> AuthResponse:
    try:
        user = auth_service.register_candidate(
            nom=data.nom,
            prenom=data.prenom,
            email=data.email,
            password=data.password,
            langue_preferee=data.langue_preferee,
        )
    except DuplicateEmail as exc:
        raise HTTPException(status_code=409, detail="An account already uses this email") from exc
    except DatabaseUnavailable as exc:
        raise HTTPException(status_code=503, detail="Account database is unavailable") from exc
    attached = _try_attach_session(data.session_id, user, attachment_service)
    return AuthResponse(
        access_token=create_access_token(user, settings),
        user=_public_user(user),
        conversation_rattachee=attached,
    )


@router.post("/login", response_model=AuthResponse)
def login(
    data: LoginRequest,
    auth_service: AuthService = Depends(get_auth_service),
    settings: JWTSettings = Depends(get_jwt_settings),
    attachment_service: ConversationAttachmentService = Depends(
        get_conversation_attachment_service
    ),
) -> AuthResponse:
    try:
        user = auth_service.authenticate(data.email, data.password)
    except InvalidCredentials as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except DatabaseUnavailable as exc:
        raise HTTPException(status_code=503, detail="Account database is unavailable") from exc
    attached = _try_attach_session(data.session_id, user, attachment_service)
    return AuthResponse(
        access_token=create_access_token(user, settings),
        user=_public_user(user),
        conversation_rattachee=attached,
    )


@router.get("/me", response_model=PublicUser)
def me(user: UserAccount = Depends(get_current_user)) -> PublicUser:
    return _public_user(user)


@router.post("/forgot-password", response_model=ForgotPasswordResponse)
def forgot_password(
    payload: ForgotPasswordRequest,
    repository: PasswordResetRepository = Depends(get_password_reset_repository),
    settings: Settings = Depends(get_settings),
) -> ForgotPasswordResponse:
    created = repository.create_password_reset_token(
        payload.email,
        settings.password_reset_expire_minutes,
    )
    if created is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Aucun compte n’a encore été créé avec cette adresse e-mail.",
        )

    user, raw_token = created
    temp_password = f"Smart-{secrets.token_urlsafe(9)}"
    reset_url = (
        f"{settings.frontend_base_url.rstrip('/')}"
        f"/reinitialiser-mot-de-passe#token={raw_token}"
    )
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
            "Password reset email failed (%s)", type(exc).__name__
        )
        if settings.environment.lower() != "development":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Service d’envoi d’e-mail temporairement indisponible.",
            ) from None
        email_sent = False

    if email_sent:
        if repository.set_password(user.id, temp_password) is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Impossible de modifier le mot de passe du compte.",
            )
    elif settings.environment.lower() == "development":
        dev_reset_url = reset_url
    else:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service d’envoi d’e-mail non configuré.",
        )

    return ForgotPasswordResponse(
        message=(
            "Un nouveau mot de passe fonctionnel vient d’être envoyé par e-mail."
            if email_sent
            else "Aucun serveur SMTP actif : utilisez le lien local ci-dessous pour définir un nouveau mot de passe."
        ),
        dev_reset_url=dev_reset_url,
    )


@router.post("/reset-password", response_model=MessageResponse)
def reset_password(
    payload: ResetPasswordRequest,
    repository: PasswordResetRepository = Depends(get_password_reset_repository),
) -> MessageResponse:
    user = repository.consume_password_reset_token(
        payload.token,
        payload.new_password,
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Lien de réinitialisation invalide ou expiré.",
        )
    return MessageResponse(message="Votre mot de passe a été modifié avec succès.")


@router.post("/change-password", response_model=MessageResponse)
def change_password(
    payload: ChangePasswordRequest,
    current_user: UserAccount = Depends(get_current_user),
    repository: PasswordResetRepository = Depends(get_password_reset_repository),
) -> MessageResponse:
    if not repository.change_password(
        current_user.id,
        payload.current_password,
        payload.new_password,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Le mot de passe actuel est incorrect.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return MessageResponse(message="Votre mot de passe a été modifié avec succès.")


@router.get("/admin/overview", response_model=AdminOverviewResponse)
def admin_overview(
    admin: UserAccount = Depends(require_admin),
    repository: UserRepository = Depends(get_user_repository),
    settings: Settings = Depends(get_settings),
) -> AdminOverviewResponse:
    try:
        total, admins, candidates = repository.get_counts()
    except DatabaseUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Account database is unavailable",
        ) from exc
    store = (
        "memory"
        if os.environ.get("AUTH_USE_IN_MEMORY", "").lower() == "true"
        else settings.auth_user_store
    )
    return AdminOverviewResponse(
        admin=_public_user(admin),
        store=store,
        total_users=total,
        total_admins=admins,
        total_candidates=candidates,
    )


@router.get("/admin/users", response_model=list[PublicUser])
def admin_list_users(
    _admin: UserAccount = Depends(require_admin),
    repository: UserRepository = Depends(get_user_repository),
) -> list[PublicUser]:
    try:
        users = repository.list_users()
    except DatabaseUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Account database is unavailable",
        ) from exc
    return [_public_user(user) for user in users]
