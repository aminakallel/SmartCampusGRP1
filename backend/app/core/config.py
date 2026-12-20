"""Application settings loaded from the process environment or a local .env."""

from functools import lru_cache
from pathlib import Path
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


ALLOWED_PG_DRIVERS = {"postgresql", "postgres", "postgresql+psycopg"}
ALLOWED_LLM_PROVIDERS = {"mock", "agents", "ollama"}
WEB_INDEX_WEEKDAYS = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}
_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
_DEFAULT_MEMORY_STORE_PATH = _ENV_FILE.parent / ".smartcampus_memory_users.json"



def _replace_scheme(url: str, scheme: str) -> str:
    prefix, sep, rest = url.partition("://")
    return f"{scheme}{sep}{rest}" if sep else url


class Settings(BaseSettings):
    app_name: str = "SmartCampus AI API"
    app_version: str = "0.1.0"
    environment: str = "development"
    web_index_scheduler_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "WEB_SOURCES_SCHEDULER_ENABLED",
            "WEB_INDEX_SCHEDULER_ENABLED",
            "web_index_scheduler_enabled",
        ),
    )
    web_index_scheduler_day: str = Field(
        default="sun",
        validation_alias=AliasChoices(
            "WEB_SOURCES_SCHEDULER_DAY",
            "WEB_INDEX_SCHEDULER_DAY",
            "web_index_scheduler_day",
        ),
    )
    web_index_scheduler_time: str = Field(
        default="02:00",
        validation_alias=AliasChoices(
            "WEB_SOURCES_SCHEDULER_TIME",
            "WEB_INDEX_SCHEDULER_TIME",
            "web_index_scheduler_time",
        ),
    )
    web_index_scheduler_timezone: str = Field(
        default="UTC",
        validation_alias=AliasChoices(
            "WEB_SOURCES_SCHEDULER_TIMEZONE",
            "WEB_INDEX_SCHEDULER_TIMEZONE",
            "web_index_scheduler_timezone",
        ),
    )
    web_index_lease_ttl_seconds: int = Field(
        default=60,
        validation_alias=AliasChoices(
            "WEB_INDEX_LEASE_TTL_SECONDS",
            "web_index_lease_ttl_seconds",
        ),
        gt=1,
    )
    web_index_lease_heartbeat_seconds: int = Field(
        default=15,
        validation_alias=AliasChoices(
            "WEB_INDEX_LEASE_HEARTBEAT_SECONDS",
            "web_index_lease_heartbeat_seconds",
        ),
        gt=0,
    )
    database_url: str = "postgresql+psycopg://smartcampus:change-me-local@127.0.0.1:55432/smartcampus"
    log_level: str = "INFO"
    cors_origins: str = ""
    jwt_secret_key: str = Field(default="", repr=False)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    auth_user_store: str = "postgres"
    smartcampus_memory_store_path: Path = _DEFAULT_MEMORY_STORE_PATH
    smartcampus_demo_admin_password: str = Field(default="", repr=False)
    frontend_base_url: str = "http://localhost:3000"
    password_reset_expire_minutes: int = 30
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = Field(default="", repr=False)
    smtp_from_email: str = "no-reply@smartcampus.local"
    smtp_use_tls: bool = True
    llm_timeout_seconds: float = Field(default=90.0, gt=0, le=180)
    llm_context_window_tokens: int = Field(default=2048, gt=700, le=131072)
    llm_tokenizer_name: str | None = None
    agents_base_url: str = "http://127.0.0.1:8001"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "mistral:instruct"
    llm_provider: str = "ollama"
    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
        populate_by_name=True,
    )

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        try:
            url = make_url(value)
            port = url.port
        except (ArgumentError, ValueError):
            raise ValueError("DATABASE_URL must be a valid PostgreSQL URL") from None

        if url.drivername not in ALLOWED_PG_DRIVERS or not url.host or not url.database:
            raise ValueError("DATABASE_URL must identify a PostgreSQL database using psycopg")

        if url.host.lower() in {"localhost", "127.0.0.1", "::1"} and port in (None, 5432):
            raise ValueError("Local DATABASE_URL must not use port 5432, reserved for PostgreSQL Odoo")
        return value

    @field_validator("llm_provider")
    @classmethod
    def validate_llm_provider(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in ALLOWED_LLM_PROVIDERS:
            raise ValueError("LLM_PROVIDER must be 'mock', 'agents', or 'ollama'")
        return normalized

    @field_validator("llm_tokenizer_name", mode="before")
    @classmethod
    def normalize_llm_tokenizer_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_secret_key(cls, value: str) -> str:
        if value and len(value) < 32:
            raise ValueError("JWT_SECRET_KEY must contain at least 32 characters")
        return value

    @field_validator("jwt_algorithm")
    @classmethod
    def validate_jwt_algorithm(cls, value: str) -> str:
        if value not in {"HS256", "HS384", "HS512"}:
            raise ValueError("JWT_ALGORITHM must be HS256, HS384 or HS512")
        return value

    @field_validator("access_token_expire_minutes")
    @classmethod
    def validate_token_lifetime(cls, value: int) -> int:
        if not 1 <= value <= 1440:
            raise ValueError("ACCESS_TOKEN_EXPIRE_MINUTES must be between 1 and 1440")
        return value

    @field_validator("password_reset_expire_minutes")
    @classmethod
    def validate_reset_lifetime(cls, value: int) -> int:
        if not 5 <= value <= 1440:
            raise ValueError("PASSWORD_RESET_EXPIRE_MINUTES must be between 5 and 1440")
        return value

    @field_validator("auth_user_store")
    @classmethod
    def validate_auth_user_store(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"postgres", "memory"}:
            raise ValueError("AUTH_USER_STORE must be 'postgres' or 'memory'")
        return normalized

    @field_validator("web_index_scheduler_day")
    @classmethod
    def validate_web_index_scheduler_day(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in WEB_INDEX_WEEKDAYS:
            raise ValueError(
                "WEB_SOURCES_SCHEDULER_DAY must be one of "
                "mon, tue, wed, thu, fri, sat, sun"
            )
        return normalized

    @field_validator("web_index_scheduler_time")
    @classmethod
    def validate_web_index_scheduler_time(cls, value: str) -> str:
        normalized = value.strip()
        if re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", normalized) is None:
            raise ValueError("WEB_SOURCES_SCHEDULER_TIME must use HH:MM (24-hour) format")
        return normalized

    @field_validator("web_index_scheduler_timezone")
    @classmethod
    def validate_web_index_scheduler_timezone(cls, value: str) -> str:
        normalized = value.strip()
        try:
            ZoneInfo(normalized)
        except (ValueError, ZoneInfoNotFoundError):
            raise ValueError(
                "WEB_SOURCES_SCHEDULER_TIMEZONE must be a valid IANA timezone"
            ) from None
        return normalized

    @field_validator("web_index_lease_heartbeat_seconds")
    @classmethod
    def validate_web_index_lease_heartbeat_seconds(cls, value: int, info) -> int:
        ttl = info.data.get("web_index_lease_ttl_seconds")
        if ttl is not None and value >= ttl:
            raise ValueError(
                "WEB_INDEX_LEASE_HEARTBEAT_SECONDS must be shorter than "
                "WEB_INDEX_LEASE_TTL_SECONDS"
            )
        return value

    @field_validator("cors_origins")
    @classmethod
    def validate_cors_origins(cls, value: str) -> str:
        origins = [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]
        for origin in origins:
            parsed = urlsplit(origin)
            try:
                parsed.port
            except ValueError:
                raise ValueError("CORS_ORIGINS contains an invalid port") from None
            if (
                origin == "*"
                or parsed.scheme not in {"http", "https"}
                or not parsed.netloc
                or not parsed.hostname
                or parsed.path
                or parsed.query
                or parsed.fragment
                or parsed.username
                or parsed.password
            ):
                raise ValueError("CORS_ORIGINS must contain explicit HTTP(S) origins; wildcard is forbidden")
        return ",".join(dict.fromkeys(origins))

    @property
    def sqlalchemy_database_url(self) -> str:
        """URL normalisée pour SQLAlchemy + psycopg."""
        return _replace_scheme(self.database_url, "postgresql+psycopg")

    @property
    def web_index_scheduler_active(self) -> bool:
        """Do not enable background crawling by accident in test processes."""
        return self.web_index_scheduler_enabled and (
            self.environment.strip().lower()
            not in {"test", "testing", "pytest", "ci"}
        )

    @property
    def psycopg_database_url(self) -> str:
        """URL normalisée pour les connexions psycopg directes."""
        return _replace_scheme(self.database_url, "postgresql")

    @property
    def allowed_origins(self) -> list[str]:
        origins = [origin for origin in self.cors_origins.split(",") if origin]
        if origins:
            return origins
        if self.environment.lower() == "development":
            return ["http://localhost:3000", "http://127.0.0.1:3000"]
        return []


@lru_cache
def get_settings() -> Settings:
    return Settings()
