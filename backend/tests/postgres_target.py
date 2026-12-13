"""Strict URL validation for PostgreSQL integration-test targets."""

import re
from urllib.parse import urlsplit

_ALLOWED_SCHEME = "postgresql+psycopg"
_ALLOWED_HOST = "127.0.0.1"
_ALLOWED_PORT = 55433
_ALLOWED_DATABASE = "/smartcampus_test"
_ERROR_MESSAGE = (
    "Invalid PostgreSQL test database target; expected the isolated "
    "127.0.0.1:55433/smartcampus_test target."
)
_USERINFO_TOKEN = r"(?:[A-Za-z0-9._~-]|[!$&'()*+,;=]|%[0-9A-Fa-f]{2})"
_USERNAME_PATTERN = re.compile(rf"(?:{_USERINFO_TOKEN})+")
_PASSWORD_PATTERN = re.compile(rf"(?:{_USERINFO_TOKEN}|:)+")


def validate_test_database_url(database_url: str) -> str:
    """Validate URL structure and the isolated target, without authenticating.

    Credentials must be present and syntactically valid URL userinfo. Their
    validity with PostgreSQL cannot be established without connecting. Errors
    intentionally omit all user-provided URL and credential content.
    """
    try:
        if not isinstance(database_url, str) or not database_url:
            raise ValueError
        if database_url != database_url.strip() or "?" in database_url or "#" in database_url:
            raise ValueError

        parsed = urlsplit(database_url)
        if (
            parsed.scheme != _ALLOWED_SCHEME
            or parsed.hostname != _ALLOWED_HOST
            or parsed.port != _ALLOWED_PORT
            or parsed.path != _ALLOWED_DATABASE
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError

        if parsed.netloc.count("@") != 1:
            raise ValueError
        userinfo, separator, _authority_host = parsed.netloc.rpartition("@")
        if not separator:
            raise ValueError
        username, password_separator, password = userinfo.partition(":")
        if (
            not password_separator
            or not _USERNAME_PATTERN.fullmatch(username)
            or not _PASSWORD_PATTERN.fullmatch(password)
        ):
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError(_ERROR_MESSAGE) from None

    return database_url