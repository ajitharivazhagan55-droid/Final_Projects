from app.config import BASE_DIR, _resolve_database_uri


def test_relative_sqlite_url_resolves_under_project_directory():
    expected_path = (BASE_DIR / "survey_validator.db").resolve().as_posix()

    assert _resolve_database_uri("sqlite:///survey_validator.db") == (
        f"sqlite:///{expected_path}"
    )


def test_memory_and_absolute_database_urls_are_preserved():
    memory_url = "sqlite:///:memory:"
    absolute_url = f"sqlite:///{(BASE_DIR / 'custom.db').resolve().as_posix()}"

    assert _resolve_database_uri(memory_url) == memory_url
    assert _resolve_database_uri(absolute_url) == absolute_url
