from unittest.mock import MagicMock, patch

from app.assistant import agent as agent_module
from app.config import settings


def test_document_agent_uses_chat_provider_settings(monkeypatch) -> None:
    monkeypatch.setattr(agent_module, "_document_agent", None)
    with (
        patch("app.assistant.agent.OpenAIProvider") as provider,
        patch("app.assistant.agent.OpenAIChatModel") as chat_model,
        patch("app.assistant.agent.Agent", return_value=object()) as agent,
    ):
        result = agent_module.get_document_agent()

    provider.assert_called_once_with(
        api_key=settings.chat_api_key,
        base_url=settings.chat_base_url,
    )
    chat_model.assert_called_once_with(
        settings.openai_chat_model,
        provider=provider.return_value,
    )
    assert result is agent.return_value
    agent.assert_called_once()


def test_document_agent_uses_configured_request_limit(monkeypatch) -> None:
    answer = object()
    run_result = MagicMock(
        output=answer,
        usage=MagicMock(
            requests=1,
            tool_calls=0,
            input_tokens=0,
            output_tokens=0,
        ),
    )
    document_agent = MagicMock()
    document_agent.run_sync.return_value = run_result
    monkeypatch.setattr(agent_module, "_document_agent", document_agent)

    with patch("app.assistant.agent.UsageLimits") as usage_limits:
        result = agent_module.run_document_agent("Question", MagicMock())

    assert result is answer
    usage_limits.assert_called_once_with(
        request_limit=settings.openai_agent_request_limit,
    )
