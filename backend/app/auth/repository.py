import hashlib
import json
import secrets
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import RLock
from typing import Protocol, runtime_checkable
from uuid import UUID, uuid4

from app.auth.models import UserAccount, UserRole
from app.auth.security import hash_password, verify_password


class DuplicateEmail(ValueError):
    """An account already uses this normalized email address."""


class UserRepository(Protocol):
    def create_candidate(self, *, nom: str, prenom: str, email: str,
                         mot_de_passe_hash: str, langue_preferee: str = "fr") -> UserAccount: ...

    def find_by_email(self, email: str) -> UserAccount | None: ...

    def get_by_id(self, user_id: UUID) -> UserAccount | None: ...

    def record_login(self, user_id: UUID) -> UserAccount | None: ...

    def list_users(self) -> list[UserAccount]: ...

    def get_counts(self) -> tuple[int, int, int]: ...


@runtime_checkable
class PasswordResetRepository(Protocol):
    def create_password_reset_token(
        self, email: str, ttl_minutes: int
    ) -> tuple[UserAccount, str] | None: ...

    def set_password(self, user_id: UUID, new_password: str) -> UserAccount | None: ...

    def change_password(
        self, user_id: UUID, current_password: str, new_password: str
    ) -> bool: ...

    def consume_password_reset_token(
        self, token: str, new_password: str
    ) -> UserAccount | None: ...


@dataclass
class _PasswordResetRecord:
    user_id: UUID
    expires_at: datetime
    used: bool = False


def _validate_new_password(password: str) -> None:
    if (
        len(password) < 12
        or not password.strip()
        or len(password.encode("utf-8")) > 1024
    ):
        raise ValueError("Password must be at least 12 characters and not all whitespace")


class InMemoryUserRepository:
    """Process-local account repository matching the SA-13 user table."""

    def __init__(self):
        self._by_id: dict[UUID, UserAccount] = {}
        self._id_by_email: dict[str, UUID] = {}
        self._reset_tokens: dict[str, _PasswordResetRecord] = {}
        self._lock = RLock()

    def create_candidate(
        self,
        *,
        nom: str,
        prenom: str,
        email: str,
        mot_de_passe_hash: str,
        langue_preferee: str = "fr",
    ) -> UserAccount:
        normalized_email = email.strip().lower()
        now = datetime.now(timezone.utc)
        user = UserAccount(
            id=uuid4(),
            nom=nom,
            prenom=prenom,
            email=normalized_email,
            mot_de_passe_hash=mot_de_passe_hash,
            role=UserRole.CANDIDAT,
            langue_preferee=langue_preferee,
            est_actif=True,
            derniere_connexion=None,
            cree_le=now,
            modifie_le=now,
        )
        return self.add(user)

    def add(self, user: UserAccount) -> UserAccount:
        """Insert a prepared account; used by trusted seed/admin provisioning only."""
        normalized_email = user.email.strip().lower()
        with self._lock:
            if normalized_email in self._id_by_email:
                raise DuplicateEmail("An account already uses this email")
            if user.id in self._by_id:
                raise ValueError("User UUID already exists")
            stored = replace(user, email=normalized_email)
            self._by_id[stored.id] = stored
            self._id_by_email[normalized_email] = stored.id
            return stored

    def find_by_email(self, email: str) -> UserAccount | None:
        with self._lock:
            user_id = self._id_by_email.get(email.strip().lower())
            return self._by_id.get(user_id) if user_id is not None else None

    def get_by_id(self, user_id: UUID) -> UserAccount | None:
        with self._lock:
            return self._by_id.get(user_id)

    def record_login(self, user_id: UUID) -> UserAccount | None:
        now = datetime.now(timezone.utc)
        with self._lock:
            user = self._by_id.get(user_id)
            if user is None:
                return None
            updated = replace(user, derniere_connexion=now, modifie_le=now)
            self._by_id[user_id] = updated
            return updated

    def list_users(self) -> list[UserAccount]:
        with self._lock:
            return list(self._by_id.values())

    def get_counts(self) -> tuple[int, int, int]:
        with self._lock:
            users = list(self._by_id.values())
        total = len(users)
        admins = sum(user.role == UserRole.ADMIN for user in users)
        candidates = sum(user.role == UserRole.CANDIDAT for user in users)
        return total, admins, candidates

    def create_password_reset_token(
        self, email: str, ttl_minutes: int
    ) -> tuple[UserAccount, str] | None:
        with self._lock:
            user_id = self._id_by_email.get(email.strip().casefold())
            user = self._by_id.get(user_id) if user_id is not None else None
            if user is None or not user.est_actif:
                return None
            for record in self._reset_tokens.values():
                if record.user_id == user.id and not record.used:
                    record.used = True
            token = secrets.token_urlsafe(32)
            self._reset_tokens[hashlib.sha256(token.encode("utf-8")).hexdigest()] = (
                _PasswordResetRecord(
                    user_id=user.id,
                    expires_at=datetime.now(timezone.utc)
                    + timedelta(minutes=ttl_minutes),
                )
            )
            return user, token

    def set_password(self, user_id: UUID, new_password: str) -> UserAccount | None:
        _validate_new_password(new_password)
        now = datetime.now(timezone.utc)
        with self._lock:
            user = self._by_id.get(user_id)
            if user is None or not user.est_actif:
                return None
            updated = replace(
                user,
                mot_de_passe_hash=hash_password(new_password),
                modifie_le=now,
            )
            self._by_id[user_id] = updated
            return updated

    def change_password(
        self, user_id: UUID, current_password: str, new_password: str
    ) -> bool:
        _validate_new_password(new_password)
        now = datetime.now(timezone.utc)
        with self._lock:
            user = self._by_id.get(user_id)
            if (
                user is None
                or not user.est_actif
                or not verify_password(current_password, user.mot_de_passe_hash)
            ):
                return False
            self._by_id[user_id] = replace(
                user,
                mot_de_passe_hash=hash_password(new_password),
                modifie_le=now,
            )
            return True

    def consume_password_reset_token(
        self, token: str, new_password: str
    ) -> UserAccount | None:
        _validate_new_password(new_password)
        token_hash = hashlib.sha256(token.strip().encode("utf-8")).hexdigest()
        now = datetime.now(timezone.utc)
        with self._lock:
            record = self._reset_tokens.get(token_hash)
            if record is None or record.used or now >= record.expires_at:
                return None
            user = self._by_id.get(record.user_id)
            if user is None or not user.est_actif:
                return None
            updated = replace(
                user,
                mot_de_passe_hash=hash_password(new_password),
                modifie_le=now,
            )
            self._by_id[user.id] = updated
            record.used = True
            return updated

    def delete(self, user_id: UUID) -> bool:
        """Remove an account created during a failed in-memory registration flow."""
        with self._lock:
            user = self._by_id.pop(user_id, None)
            if user is None:
                return False
            self._id_by_email.pop(user.email, None)
            return True

    def clear(self) -> None:
        with self._lock:
            self._by_id.clear()
            self._id_by_email.clear()
            self._reset_tokens.clear()


class JsonFileUserRepository(InMemoryUserRepository):
    """Local-development user repository compatible with the legacy JSON store."""

    _DEFAULT_ADMIN_ID = UUID("5b935c1c-8e7a-4fbd-a05d-18e18fa20001")
    _DEFAULT_ADMIN_EMAIL = "admin@smartcampus.test"

    def __init__(self, path: Path, demo_admin_password: str = "") -> None:
        super().__init__()
        self._path = path
        self._load()
        if not any(user.role == UserRole.ADMIN for user in self._by_id.values()):
            if not demo_admin_password:
                raise RuntimeError(
                    "SMARTCAMPUS_DEMO_ADMIN_PASSWORD is required when AUTH_USER_STORE=memory "
                    "and the JSON store has no administrator"
                )
            _validate_new_password(demo_admin_password)
            now = datetime.now(timezone.utc)
            self.add(
                UserAccount(
                    id=self._DEFAULT_ADMIN_ID,
                    nom="Administrateur",
                    prenom="SmartCampus",
                    email=self._DEFAULT_ADMIN_EMAIL,
                    mot_de_passe_hash=hash_password(demo_admin_password),
                    role=UserRole.ADMIN,
                    langue_preferee="fr",
                    est_actif=True,
                    derniere_connexion=None,
                    cree_le=now,
                    modifie_le=now,
                )
            )
            self._save()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError("Unable to read the local authentication user store") from exc
        if not isinstance(data, list):
            raise RuntimeError("The local authentication user store must contain a JSON list")

        now = datetime.now(timezone.utc)
        for index, item in enumerate(data):
            if not isinstance(item, dict):
                raise RuntimeError(f"Invalid local user record at index {index}")
            try:
                password_hash = item["mot_de_passe_hash"]
                email = item["email"]
                nom = item["nom"]
                prenom = item["prenom"]
                language = item.get("langue_preferee", "fr")
                active = item.get("est_actif", True)
                if not all(
                    isinstance(value, str) and value
                    for value in (password_hash, email, nom, prenom, language)
                ) or not isinstance(active, bool):
                    raise ValueError("Invalid user field")
                self.add(
                    UserAccount(
                        id=UUID(str(item["id"])),
                        nom=nom,
                        prenom=prenom,
                        email=email,
                        mot_de_passe_hash=password_hash,
                        role=UserRole(item["role"]),
                        langue_preferee=language,
                        est_actif=active,
                        derniere_connexion=None,
                        cree_le=now,
                        modifie_le=now,
                    )
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise RuntimeError(f"Invalid local user record at index {index}") from exc

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            data = [
                {
                    "id": str(user.id),
                    "nom": user.nom,
                    "prenom": user.prenom,
                    "email": user.email,
                    "mot_de_passe_hash": user.mot_de_passe_hash,
                    "role": user.role.value,
                    "langue_preferee": user.langue_preferee,
                    "est_actif": user.est_actif,
                }
                for user in self._by_id.values()
            ]
            temporary_path = self._path.with_suffix(".tmp")
            temporary_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            temporary_path.replace(self._path)

    def create_candidate(
        self,
        *,
        nom: str,
        prenom: str,
        email: str,
        mot_de_passe_hash: str,
        langue_preferee: str = "fr",
    ) -> UserAccount:
        user = super().create_candidate(
            nom=nom,
            prenom=prenom,
            email=email,
            mot_de_passe_hash=mot_de_passe_hash,
            langue_preferee=langue_preferee,
        )
        self._save()
        return user

    def record_login(self, user_id: UUID) -> UserAccount | None:
        user = super().record_login(user_id)
        if user is not None:
            self._save()
        return user

    def set_password(self, user_id: UUID, new_password: str) -> UserAccount | None:
        user = super().set_password(user_id, new_password)
        if user is not None:
            self._save()
        return user

    def change_password(
        self, user_id: UUID, current_password: str, new_password: str
    ) -> bool:
        changed = super().change_password(user_id, current_password, new_password)
        if changed:
            self._save()
        return changed

    def consume_password_reset_token(
        self, token: str, new_password: str
    ) -> UserAccount | None:
        user = super().consume_password_reset_token(token, new_password)
        if user is not None:
            self._save()
        return user
