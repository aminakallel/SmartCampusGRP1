import pytest

from tests.postgres_target import validate_test_database_url


VALID_URL = "postgresql+psycopg://test_user:test_password@127.0.0.1:55433/smartcampus_test"
_ERROR_MESSAGE = (
    "Invalid PostgreSQL test database target; expected the isolated "
    "127.0.0.1:55433/smartcampus_test target."
)


def test_accepts_the_exact_isolated_target_without_rewriting_credentials():
    assert validate_test_database_url(VALID_URL) == VALID_URL


@pytest.mark.parametrize(
    "database_url",
    [
        "postgresql+psycopg://test_user:secret@127.0.0.1:55432/smartcampus",
        "postgresql+psycopg://test_user:secret@127.0.0.1:5432/smartcampus_test",
        "postgresql+psycopg://test_user:secret@127.0.0.1:55434/smartcampus_test",
        "postgresql+psycopg://test_user:secret@localhost:55433/smartcampus_test",
        "postgresql+psycopg://test_user:secret@127.0.0.2:55433/smartcampus_test",
        "postgresql+psycopg://test_user:secret@db:55433/smartcampus_test",
        "postgresql://test_user:secret@127.0.0.1:55433/smartcampus_test",
        "postgres://test_user:secret@127.0.0.1:55433/smartcampus_test",
        "postgresql+psycopg2://test_user:secret@127.0.0.1:55433/smartcampus_test",
        "postgresql+psycopg://test_user:secret@127.0.0.1:55433/other_database",
        "postgresql+psycopg://test_user:secret@127.0.0.1:55433/",
        "postgresql+psycopg://test_user:secret@127.0.0.1/smartcampus_test",
        "postgresql+psycopg://test_user:secret@127.0.0.1:not-a-port/smartcampus_test",
        "postgresql+psycopg://test_user:secret@[::1]:55433/smartcampus_test",
        "postgresql+psycopg://test_user:secret@127.0.0.1:55433/smartcampus_test?host=other",
        "postgresql+psycopg://test_user:secret@127.0.0.1:55433/smartcampus_test#fragment",
        "postgresql+psycopg://test_user:secret@127.0.0.1:55433/smartcampus_test?",
        "postgresql+psycopg://test_user:secret@127.0.0.1:55433/smartcampus_test#",
        "postgresql+psycopg://:secret@127.0.0.1:55433/smartcampus_test",
        "postgresql+psycopg://test_user:@127.0.0.1:55433/smartcampus_test",
        "postgresql+psycopg://127.0.0.1:55433/smartcampus_test",
        "postgresql+psycopg://test_user@127.0.0.1:55433/smartcampus_test",
        "postgresql+psycopg://bad%XXuser:secret@127.0.0.1:55433/smartcampus_test",
        "postgresql+psycopg://test_user:bad%Q1secret@127.0.0.1:55433/smartcampus_test",
        "postgresql+psycopg://first:secret@second@127.0.0.1:55433/smartcampus_test",
        "not a database URL containing private-credentials",
        "",
    ],
)
def test_rejects_invalid_url_or_credentials_with_generic_error(database_url):
    with pytest.raises(ValueError) as exc_info:
        validate_test_database_url(database_url)

    message = str(exc_info.value)
    assert message == _ERROR_MESSAGE
    assert "secret" not in message
    assert "test_user" not in message
    assert "private-credentials" not in message
    assert "postgresql+psycopg://" not in message
    if database_url:
        assert database_url not in message