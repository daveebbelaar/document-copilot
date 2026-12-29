from unittest.mock import patch

from app.config import settings
from app.retrieval.embeddings import _client


def test_query_embedding_client_uses_embedding_provider_settings() -> None:
    with patch("app.retrieval.embeddings.OpenAI") as openai_client:
        _client()

    openai_client.assert_called_once_with(
        api_key=settings.embedding_api_key,
        base_url=settings.embedding_base_url,
    )
