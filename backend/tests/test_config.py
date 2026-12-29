import pytest
from pydantic import ValidationError

from app.config import _BACKEND_ENV_FILE, Settings


def test_env_file_path_is_independent_of_working_directory() -> None:
    assert _BACKEND_ENV_FILE.is_absolute()
    assert _BACKEND_ENV_FILE.name == ".env"
    assert _BACKEND_ENV_FILE.parent.name == "backend"


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "supabase_url": "https://example.supabase.co",
        "supabase_anon_key": "anon",
        "supabase_service_role_key": "service-role",
        "database_url": "postgresql://postgres:password@db.example.supabase.co/postgres",
        "OPENROUTER_API_KEY": "chat-test-key",
        "OPENROUTER_BASE_URL": "https://openrouter.example/v1",
        "OPENROUTER_CHAT_MODEL": "test-chat-model",
        "GEMINI_API_KEY": "embedding-test-key",
        "GEMINI_BASE_URL": "https://gemini.example/v1",
        "GEMINI_EMBEDDING_MODEL": "embedding-model",
        "GEMINI_EMBEDDING_DIMENSIONS": 768,
        "ALLOWED_ORIGINS": ["http://localhost:5173"],
    }
    values.update(overrides)
    return Settings(**values)


def test_model_settings_keep_chat_and_embedding_providers_separate() -> None:
    settings = _settings()

    assert settings.chat_api_key == "chat-test-key"
    assert settings.chat_base_url == "https://openrouter.example/v1"
    assert settings.openai_chat_model == "test-chat-model"
    assert settings.embedding_api_key == "embedding-test-key"
    assert settings.embedding_base_url == "https://gemini.example/v1"
    assert settings.openai_embedding_model == "embedding-model"


def test_chat_model_accepts_existing_environment_variable_name() -> None:
    values = {
        "supabase_url": "https://example.supabase.co",
        "supabase_anon_key": "anon",
        "supabase_service_role_key": "service-role",
        "database_url": "postgresql://postgres:password@db.example.supabase.co/postgres",
        "OPENROUTER_API_KEY": "chat-test-key",
        "OPENROUTER_BASE_URL": "https://openrouter.example/v1",
        "GEMINI_CHAT_MODEL": "existing-chat-model",
        "GEMINI_API_KEY": "embedding-test-key",
        "GEMINI_BASE_URL": "https://gemini.example/v1",
        "GEMINI_EMBEDDING_MODEL": "embedding-model",
        "GEMINI_EMBEDDING_DIMENSIONS": 768,
        "ALLOWED_ORIGINS": ["http://localhost:5173"],
    }

    assert Settings(**values).openai_chat_model == "existing-chat-model"


def test_runtime_database_url_defaults_to_direct_connection() -> None:
    settings = _settings(database_runtime_url=None)

    assert settings.app_database_url == settings.database_url


def test_allowed_origins_accepts_comma_separated_values() -> None:
    settings = _settings(
        ALLOWED_ORIGINS="https://app.example.com, https://preview.example.com"
    )

    assert settings.cors_origins == [
        "https://app.example.com",
        "https://preview.example.com",
    ]


def test_runtime_database_url_accepts_session_pooler() -> None:
    runtime_url = (
        "postgresql://postgres.project-ref:password@"
        "aws-0-region.pooler.supabase.com:5432/postgres"
    )

    settings = _settings(database_runtime_url=runtime_url)

    assert settings.app_database_url == runtime_url
    assert settings.database_url.endswith("@db.example.supabase.co/postgres")


def test_runtime_database_url_rejects_transaction_pooler() -> None:
    with pytest.raises(ValidationError, match="session pooler"):
        _settings(
            database_runtime_url=(
                "postgresql://postgres.project-ref:password@"
                "aws-0-region.pooler.supabase.com:6543/postgres"
            )
        )
