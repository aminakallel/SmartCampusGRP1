"""User persistence backends for SA-28 authentication (PostgreSQL and in-memory demo)."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.auth.schemas import RegisterRequest, RoleUtilisateur, UserPublic
from app.core.config import Settings, get_settings
from app.core.passwords import hash_password, validate_password, verify_password
from app.db.database import SessionLocal

DEFAULT_MEMORY_ADMIN_ID = "5b935c1c-8e7a-4fbd-a05d-18e18fa20001"
DEFAULT_MEMORY_ADMIN_EMAIL = "admin@smartcampus.test"
DEFAULT_MEMORY_ADMIN_PASSWORD_ENV = "SMARTCAMPUS_DEMO_ADMIN_PASSWORD"
_DEFAULT_MEMORY_FILE = Path(__file__).resolve().parents[2] / ".smartcampus_memory_users.json"


@dataclass
class _StoredUser:
    id: str
    nom: str
    prenom: str
    email: str
    mot_de_passe_hash: str
    role: RoleUtilisateur
    langue_preferee: str = "fr"
    est_actif: bool = True

    def to_public(self) -> UserPublic:
        return UserPublic(
            id=self.id,
            nom=self.nom,
            prenom=self.prenom,
            email=self.email,
            role=self.role,
            langue_preferee=self.langue_preferee,  # type: ignore[arg-type]
            est_actif=self.est_actif,
        )


class AuthStore(Protocol):
    """Contract implemented by PostgreSQL and memory user stores."""

    def authenticate_status(
        self, email: str, password: str
    ) -> tuple[UserPublic | None, str]: ...

    def authenticate(self, email: str, password: str) -> UserPublic | None: ...

    def get_user_by_email(self, email: str) -> UserPublic | None: ...

    def set_password(self, user_id: str, new_password: str) -> UserPublic | None: ...

    def change_password(
        self, user_id: str, current_password: str, new_password: str
    ) -> bool: ...

    def get_user_by_id(self, user_id: str) -> UserPublic | None: ...

    def register_candidate(self, payload: RegisterRequest) -> UserPublic: ...

    def list_users(self) -> list[UserPublic]: ...

    def get_counts(self) -> tuple[int, int, int]: ...

    def create_password_reset_token(
        self, email: str, ttl_minutes: int
    ) -> tuple[UserPublic, str] | None: ...

    def consume_password_reset_token(
        self, token: str, new_password: str
    ) -> UserPublic | None: ...


@dataclass
class _ResetTokenRecord:
    user_id: str
    expires_at: datetime
    used: bool = False


def _hash_reset_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class MemoryUserStore:
    """Process-local user store for development without PostgreSQL (optionally persisted to JSON)."""

    def __init__(
        self,
        demo_admin_password: str | None = None,
        persist_path: Path | None = None,
    ) -> None:
        self._users_by_id: dict[str, _StoredUser] = {}
        self._id_by_email: dict[str, str] = {}
        self._reset_tokens: dict[str, _ResetTokenRecord] = {}
        self._persist_path = persist_path

        if self._persist_path is not None:
            self._load_from_disk()

        if not any(u.role == "admin" for u in self._users_by_id.values()):
            secret = (
                demo_admin_password
                or os.environ.get(DEFAULT_MEMORY_ADMIN_PASSWORD_ENV)
            )
            if not secret:
                raise RuntimeError(
                    f"{DEFAULT_MEMORY_ADMIN_PASSWORD_ENV} is required when AUTH_USER_STORE=memory"
                )
            validate_password(secret)
            admin = _StoredUser(
                id=DEFAULT_MEMORY_ADMIN_ID,
                nom="Administrateur",
                prenom="SmartCampus",
                email=DEFAULT_MEMORY_ADMIN_EMAIL,
                mot_de_passe_hash=hash_password(secret),
                role="admin",
                langue_preferee="fr",
                est_actif=True,
            )
            self._users_by_id[admin.id] = admin
            self._id_by_email[admin.email.casefold()] = admin.id
            self._save_to_disk()

    def _load_from_disk(self) -> None:
        if self._persist_path is None or not self._persist_path.exists():
            return
        try:
            raw = json.loads(self._persist_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, list):
            return
        for item in raw:
            if not isinstance(item, dict):
                continue
            try:
                user = _StoredUser(
                    id=str(item["id"]),
                    nom=str(item["nom"]),
                    prenom=str(item["prenom"]),
                    email=str(item["email"]),
                    mot_de_passe_hash=str(item["mot_de_passe_hash"]),
                    role=item["role"],
                    langue_preferee=str(item.get("langue_preferee", "fr")),
                    est_actif=bool(item.get("est_actif", True)),
                )
            except (KeyError, TypeError):
                continue
            self._users_by_id[user.id] = user
            self._id_by_email[user.email.casefold()] = user.id

    def _save_to_disk(self) -> None:
        if self._persist_path is None:
            return
        payload = [asdict(u) for u in self._users_by_id.values()]
        tmp_path = self._persist_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp_path.replace(self._persist_path)

    def authenticate_status(
        self, email: str, password: str
    ) -> tuple[UserPublic | None, str]:
        uid = self._id_by_email.get(email.strip().casefold())
        if uid is None:
            return None, "not_found"
        record = self._users_by_id[uid]
        if not record.est_actif:
            return None, "inactive"
        if not verify_password(record.mot_de_passe_hash, password):
            return None, "wrong_password"
        return record.to_public(), "ok"

    def authenticate(self, email: str, password: str) -> UserPublic | None:
        user, _ = self.authenticate_status(email, password)
        return user

    def get_user_by_email(self, email: str) -> UserPublic | None:
        uid = self._id_by_email.get(email.strip().casefold())
        if uid is None:
            return None
        record = self._users_by_id[uid]
        if not record.est_actif:
            return None
        return record.to_public()

    def set_password(self, user_id: str, new_password: str) -> UserPublic | None:
        validate_password(new_password)
        record = self._users_by_id.get(user_id)
        if record is None or not record.est_actif:
            return None
        record.mot_de_passe_hash = hash_password(new_password)
        self._save_to_disk()
        return record.to_public()

    def change_password(
        self, user_id: str, current_password: str, new_password: str
    ) -> bool:
        validate_password(new_password)
        record = self._users_by_id.get(user_id)
        if (
            record is None
            or not record.est_actif
            or not verify_password(record.mot_de_passe_hash, current_password)
        ):
            return False
        record.mot_de_passe_hash = hash_password(new_password)
        self._save_to_disk()
        return True

    def get_user_by_id(self, user_id: str) -> UserPublic | None:
        record = self._users_by_id.get(user_id)
        if record is None or not record.est_actif:
            return None
        return record.to_public()

    def _create_user(
        self,
        *,
        nom: str,
        prenom: str,
        email: str,
        password: str,
        role: RoleUtilisateur,
        langue_preferee: str,
    ) -> UserPublic:
        normalized_email = email.strip().lower()
        if normalized_email.casefold() in self._id_by_email:
            raise HTTPException(status_code=409, detail="Un compte existe déjà avec cette adresse e-mail.")
        if role == "admin" and any(
            user.role == "admin" for user in self._users_by_id.values()
        ):
            raise HTTPException(
                status_code=409,
                detail="Un seul compte administrateur est autorisé.",
            )
        try:
            validate_password(password)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        uid = str(uuid4())
        record = _StoredUser(
            id=uid,
            nom=nom,
            prenom=prenom,
            email=normalized_email,
            mot_de_passe_hash=hash_password(password),
            role=role,
            langue_preferee=langue_preferee,
            est_actif=True,
        )
        self._users_by_id[uid] = record
        self._id_by_email[normalized_email.casefold()] = uid
        self._save_to_disk()
        return record.to_public()

    def register_candidate(self, payload: RegisterRequest) -> UserPublic:
        return self._create_user(
            nom=payload.nom,
            prenom=payload.prenom,
            email=payload.email,
            password=payload.password,
            role="candidat",
            langue_preferee=payload.langue_preferee,
        )

    def list_users(self) -> list[UserPublic]:
        return [u.to_public() for u in self._users_by_id.values()]

    def get_counts(self) -> tuple[int, int, int]:
        users = list(self._users_by_id.values())
        total = len(users)
        admins = sum(1 for u in users if u.role == "admin")
        candidates = sum(1 for u in users if u.role == "candidat")
        return total, admins, candidates

    def create_password_reset_token(
        self, email: str, ttl_minutes: int
    ) -> tuple[UserPublic, str] | None:
        uid = self._id_by_email.get(email.strip().casefold())
        if uid is None:
            return None
        record = self._users_by_id[uid]
        if not record.est_actif:
            return None
        for existing in self._reset_tokens.values():
            if existing.user_id == uid and not existing.used:
                existing.used = True
        raw_token = secrets.token_urlsafe(32)
        self._reset_tokens[_hash_reset_token(raw_token)] = _ResetTokenRecord(
            user_id=uid,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes),
        )
        return record.to_public(), raw_token

    def consume_password_reset_token(
        self, token: str, new_password: str
    ) -> UserPublic | None:
        try:
            validate_password(new_password)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        token_record = self._reset_tokens.get(_hash_reset_token(token.strip()))
        if token_record is None or token_record.used:
            return None
        if datetime.now(timezone.utc) >= token_record.expires_at:
            return None
        user = self._users_by_id.get(token_record.user_id)
        if user is None or not user.est_actif:
            return None
        user.mot_de_passe_hash = hash_password(new_password)
        token_record.used = True
        self._save_to_disk()
        return user.to_public()


class PostgresUserStore:
    """PostgreSQL-backed store querying ``public.utilisateur``."""

    def authenticate_status(
        self, email: str, password: str
    ) -> tuple[UserPublic | None, str]:
        try:
            with SessionLocal() as session:
                row = session.execute(
                    text(
                        """SELECT id::text AS id, nom, prenom, email, mot_de_passe_hash,
                                  role::text AS role, langue_preferee::text AS langue_preferee,
                                  est_actif
                             FROM public.utilisateur
                            WHERE lower(email) = lower(:email)
                            LIMIT 1"""
                    ),
                    {"email": email.strip()},
                ).mappings().one_or_none()
                if row is None:
                    return None, "not_found"
                if not row["est_actif"]:
                    return None, "inactive"
                if not verify_password(row["mot_de_passe_hash"], password):
                    return None, "wrong_password"
                session.execute(
                    text(
                        """UPDATE public.utilisateur
                              SET derniere_connexion = now(),
                                  modifie_le = now()
                            WHERE id = CAST(:id AS uuid)"""
                    ),
                    {"id": row["id"]},
                )
                session.commit()
                return (
                    UserPublic(
                        id=row["id"],
                        nom=row["nom"],
                        prenom=row["prenom"],
                        email=row["email"],
                        role=row["role"],
                        langue_preferee=row["langue_preferee"],
                        est_actif=row["est_actif"],
                    ),
                    "ok",
                )
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Database unavailable") from None

    def authenticate(self, email: str, password: str) -> UserPublic | None:
        user, _ = self.authenticate_status(email, password)
        return user

    def get_user_by_email(self, email: str) -> UserPublic | None:
        try:
            with SessionLocal() as session:
                row = session.execute(
                    text(
                        """SELECT id::text AS id, nom, prenom, email,
                                  role::text AS role, langue_preferee::text AS langue_preferee,
                                  est_actif
                             FROM public.utilisateur
                            WHERE lower(email) = lower(:email)
                            LIMIT 1"""
                    ),
                    {"email": email.strip()},
                ).mappings().one_or_none()
                if row is None or not row["est_actif"]:
                    return None
                return UserPublic(**dict(row))
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Database unavailable") from None

    def set_password(self, user_id: str, new_password: str) -> UserPublic | None:
        validate_password(new_password)
        new_hash = hash_password(new_password)
        try:
            with SessionLocal() as session:
                row = session.execute(
                    text(
                        """UPDATE public.utilisateur
                              SET mot_de_passe_hash = :new_hash,
                                  modifie_le = now()
                            WHERE id = CAST(:uid AS uuid)
                              AND est_actif = TRUE
                        RETURNING id::text AS id, nom, prenom, email,
                                  role::text AS role, langue_preferee::text AS langue_preferee,
                                  est_actif"""
                    ),
                    {"new_hash": new_hash, "uid": user_id},
                ).mappings().one_or_none()
                session.commit()
                return UserPublic(**dict(row)) if row is not None else None
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Database unavailable") from None

    def change_password(
        self, user_id: str, current_password: str, new_password: str
    ) -> bool:
        validate_password(new_password)
        new_hash = hash_password(new_password)
        try:
            with SessionLocal() as session:
                row = session.execute(
                    text(
                        """SELECT mot_de_passe_hash
                             FROM public.utilisateur
                            WHERE id = CAST(:uid AS uuid)
                              AND est_actif = TRUE
                            FOR UPDATE"""
                    ),
                    {"uid": user_id},
                ).mappings().one_or_none()
                if row is None or not verify_password(
                    row["mot_de_passe_hash"], current_password
                ):
                    return False
                session.execute(
                    text(
                        """UPDATE public.utilisateur
                              SET mot_de_passe_hash = :new_hash,
                                  modifie_le = now()
                            WHERE id = CAST(:uid AS uuid)"""
                    ),
                    {"new_hash": new_hash, "uid": user_id},
                )
                session.commit()
                return True
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Database unavailable") from None

    def get_user_by_id(self, user_id: str) -> UserPublic | None:
        try:
            UUID(user_id)
        except ValueError:
            return None
        try:
            with SessionLocal() as session:
                row = session.execute(
                    text(
                        """SELECT id::text AS id, nom, prenom, email,
                                  role::text AS role, langue_preferee::text AS langue_preferee,
                                  est_actif
                             FROM public.utilisateur
                            WHERE id = CAST(:id AS uuid)
                            LIMIT 1"""
                    ),
                    {"id": user_id},
                ).mappings().one_or_none()
                if row is None or not row["est_actif"]:
                    return None
                return UserPublic(**dict(row))
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Database unavailable") from None

    def _insert_user(
        self,
        *,
        nom: str,
        prenom: str,
        email: str,
        password: str,
        role: RoleUtilisateur,
        langue_preferee: str,
    ) -> UserPublic:
        try:
            validate_password(password)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        uid = uuid4()
        password_hash = hash_password(password)
        normalized_email = email.strip().lower()
        try:
            with SessionLocal() as session:
                session.execute(
                    text(
                        """INSERT INTO public.utilisateur (
                               id, nom, prenom, email, mot_de_passe_hash, role,
                               langue_preferee, est_actif
                           ) VALUES (
                               :id, :nom, :prenom, :email, :mot_de_passe_hash,
                               CAST(:role AS public.role_utilisateur),
                               CAST(:langue_preferee AS public.langue_echange), TRUE
                           )"""
                    ),
                    {
                        "id": uid,
                        "nom": nom,
                        "prenom": prenom,
                        "email": normalized_email,
                        "mot_de_passe_hash": password_hash,
                        "role": role,
                        "langue_preferee": langue_preferee,
                    },
                )
                session.commit()
        except IntegrityError:
            raise HTTPException(status_code=409, detail="Un compte existe déjà avec cette adresse e-mail.") from None
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Database unavailable") from None

        return UserPublic(
            id=str(uid),
            nom=nom,
            prenom=prenom,
            email=normalized_email,
            role=role,
            langue_preferee=langue_preferee,  # type: ignore[arg-type]
            est_actif=True,
        )

    def register_candidate(self, payload: RegisterRequest) -> UserPublic:
        return self._insert_user(
            nom=payload.nom,
            prenom=payload.prenom,
            email=payload.email,
            password=payload.password,
            role="candidat",
            langue_preferee=payload.langue_preferee,
        )

    def list_users(self) -> list[UserPublic]:
        try:
            with SessionLocal() as session:
                rows = session.execute(
                    text(
                        """SELECT id::text AS id, nom, prenom, email,
                                  role::text AS role, langue_preferee::text AS langue_preferee,
                                  est_actif
                             FROM public.utilisateur
                            ORDER BY cree_le DESC, email ASC"""
                    )
                ).mappings().all()
                return [UserPublic(**dict(row)) for row in rows]
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Database unavailable") from None

    def get_counts(self) -> tuple[int, int, int]:
        try:
            with SessionLocal() as session:
                row = session.execute(
                    text(
                        """SELECT count(*)::int AS total,
                                  count(*) FILTER (WHERE role::text = 'admin')::int AS admins,
                                  count(*) FILTER (WHERE role::text = 'candidat')::int AS candidates
                             FROM public.utilisateur"""
                    )
                ).mappings().one()
                return row["total"], row["admins"], row["candidates"]
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Database unavailable") from None

    def create_password_reset_token(
        self, email: str, ttl_minutes: int
    ) -> tuple[UserPublic, str] | None:
        raw_token = secrets.token_urlsafe(32)
        token_hash = _hash_reset_token(raw_token)
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)
        try:
            with SessionLocal() as session:
                row = session.execute(
                    text(
                        """SELECT id::text AS id, nom, prenom, email,
                                  role::text AS role, langue_preferee::text AS langue_preferee,
                                  est_actif
                             FROM public.utilisateur
                            WHERE lower(email) = lower(:email)
                            LIMIT 1"""
                    ),
                    {"email": email.strip()},
                ).mappings().one_or_none()
                if row is None or not row["est_actif"]:
                    return None
                session.execute(
                    text(
                        """UPDATE public.password_reset_tokens
                              SET used_at = now()
                            WHERE utilisateur_id = CAST(:uid AS uuid)
                              AND used_at IS NULL"""
                    ),
                    {"uid": row["id"]},
                )
                session.execute(
                    text(
                        """INSERT INTO public.password_reset_tokens (
                               id, utilisateur_id, token_hash, expires_at
                           ) VALUES (
                               :id, CAST(:uid AS uuid), :token_hash, :expires_at
                           )"""
                    ),
                    {
                        "id": uuid4(),
                        "uid": row["id"],
                        "token_hash": token_hash,
                        "expires_at": expires_at,
                    },
                )
                session.commit()
                return UserPublic(**dict(row)), raw_token
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Database unavailable") from None

    def consume_password_reset_token(
        self, token: str, new_password: str
    ) -> UserPublic | None:
        try:
            validate_password(new_password)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        token_hash = _hash_reset_token(token.strip())
        try:
            with SessionLocal() as session:
                row = session.execute(
                    text(
                        """SELECT t.id::text AS token_id, u.id::text AS id, u.nom, u.prenom,
                                  u.email, u.role::text AS role,
                                  u.langue_preferee::text AS langue_preferee, u.est_actif
                             FROM public.password_reset_tokens t
                             JOIN public.utilisateur u ON u.id = t.utilisateur_id
                            WHERE t.token_hash = :token_hash
                              AND t.used_at IS NULL
                              AND t.expires_at > now()
                            FOR UPDATE OF t"""
                    ),
                    {"token_hash": token_hash},
                ).mappings().one_or_none()
                if row is None or not row["est_actif"]:
                    return None
                new_hash = hash_password(new_password)
                session.execute(
                    text(
                        """UPDATE public.utilisateur
                              SET mot_de_passe_hash = :new_hash,
                                  modifie_le = now()
                            WHERE id = CAST(:uid AS uuid)"""
                    ),
                    {"new_hash": new_hash, "uid": row["id"]},
                )
                session.execute(
                    text(
                        """UPDATE public.password_reset_tokens
                              SET used_at = now()
                            WHERE id = CAST(:token_id AS uuid)"""
                    ),
                    {"token_id": row["token_id"]},
                )
                session.commit()
                return UserPublic(
                    id=row["id"],
                    nom=row["nom"],
                    prenom=row["prenom"],
                    email=row["email"],
                    role=row["role"],
                    langue_preferee=row["langue_preferee"],
                    est_actif=row["est_actif"],
                )
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Database unavailable") from None


_MEMORY_STORE: MemoryUserStore | None = None


def reset_memory_store(
    demo_admin_password: str | None = None,
    persist_path: Path | None = None,
) -> MemoryUserStore:
    """Reset the process-local memory store (intended for tests or dev restarts)."""
    global _MEMORY_STORE
    _MEMORY_STORE = MemoryUserStore(
        demo_admin_password=demo_admin_password,
        persist_path=persist_path,
    )
    return _MEMORY_STORE


def get_user_store(settings: Settings = Depends(get_settings)) -> AuthStore:
    """Resolve the active authentication user store from application settings."""
    global _MEMORY_STORE
    if settings.auth_user_store == "memory":
        if _MEMORY_STORE is None:
            try:
                _MEMORY_STORE = MemoryUserStore(
                    demo_admin_password=settings.smartcampus_demo_admin_password or None,
                    persist_path=(
                        settings.smartcampus_memory_store_path
                        or _DEFAULT_MEMORY_FILE
                    ),
                )
            except RuntimeError as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from None
        return _MEMORY_STORE
    return PostgresUserStore()
