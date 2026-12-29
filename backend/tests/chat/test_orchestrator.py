import time
import uuid
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic_ai.exceptions import ModelRateLimitError, UsageLimitExceeded

from app.assistant.outputs import Citation, GroundedAnswer
from app.auth.dependencies import CurrentUser
from app.chat.orchestrator import run_turn
from app.grounding.validator import ValidationResult
from app.retrieval.types import RetrievedPassage
from app.schemas.chat import TextPart, UIMessage


def _passage() -> RetrievedPassage:
    return RetrievedPassage(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        chunk_index=0,
        text="Azure revenue increased 29%.",
        page="5",
        section="MD&A",
        fusion_score=0.7,
        ticker="MSFT",
        company_name="Microsoft Corporation",
        form="10-K",
        filing_date=date(2024, 7, 30),
        fiscal_year=2024,
        accession_number="0000789019-24-000012",
    )


@pytest.mark.anyio
async def test_run_turn_reports_model_quota_error() -> None:
    user_message = UIMessage(role="user", parts=[TextPart(text="Question")])
    quota_error = ModelRateLimitError(
        model_name="gemini-3.8-flash",
        message="daily request quota exceeded",
    )

    with patch(
        "app.chat.orchestrator.run_document_agent",
        side_effect=quota_error,
    ):
        events = [
            event
            async for event in run_turn(
                session=MagicMock(),
                thread_id=uuid.uuid4(),
                user=CurrentUser(
                    id=str(uuid.uuid4()),
                    email="a@example.com",
                    last_sign_in_at=None,
                ),
                user_message=user_message,
                retriever=MagicMock(),
            )
        ]

    assert len(events) == 1
    assert "configured AI provider's request quota" in events[0]
    assert "chat or embedding provider quota and billing" in events[0]


@pytest.mark.anyio
async def test_run_turn_reports_agent_request_limit() -> None:
    user_message = UIMessage(role="user", parts=[TextPart(text="Question")])
    request_limit_error = UsageLimitExceeded("request limit exceeded")

    with patch(
        "app.chat.orchestrator.run_document_agent",
        side_effect=request_limit_error,
    ):
        events = [
            event
            async for event in run_turn(
                session=MagicMock(),
                thread_id=uuid.uuid4(),
                user=CurrentUser(
                    id=str(uuid.uuid4()),
                    email="a@example.com",
                    last_sign_in_at=None,
                ),
                user_message=user_message,
                retriever=MagicMock(),
            )
        ]

    assert len(events) == 1
    assert "reached its request limit" in events[0]
    assert "Try a more focused question" in events[0]


@pytest.mark.anyio
async def test_run_turn_streams_grounded_answer_and_persists() -> None:
    passage = _passage()
    grounded = GroundedAnswer(
        answer="Azure grew [1].",
        citations=[
            Citation(
                citation_index=1,
                chunk_id=passage.chunk_id,
                excerpt="Azure revenue increased 29%.",
            )
        ],
    )
    user_message = UIMessage(role="user", parts=[TextPart(text="Azure growth?")])
    events: list[str] = []

    def fake_run(query: str, deps) -> GroundedAnswer:
        deps.emit_status("searching", "Searching SEC filings…")
        time.sleep(0.05)
        deps.registry.register(passage)
        return grounded

    fake_validator = MagicMock()
    fake_validator.validate = AsyncMock(return_value=ValidationResult(ok=True))

    with (
        patch("app.chat.orchestrator.run_document_agent", fake_run),
        patch("app.chat.orchestrator.GroundingValidator", return_value=fake_validator),
        patch(
            "app.chat.streaming.append_grounded_turn",
            AsyncMock(),
        ) as mock_persist,
    ):
        async for event in run_turn(
            session=MagicMock(),
            thread_id=uuid.uuid4(),
            user=CurrentUser(
                id=str(uuid.uuid4()),
                email="a@example.com",
                last_sign_in_at=None,
            ),
            user_message=user_message,
            retriever=MagicMock(),
        ):
            events.append(event)

    assert events[0].startswith('data: {"type":"data-status"')
    assert any('"stage":"searching"' in event for event in events)
    assert any('"type":"text-delta"' in event for event in events)
    assert any('"type":"data-citation"' in event for event in events)
    mock_persist.assert_awaited_once()
    persisted = mock_persist.await_args.kwargs["assistant_message"]
    part_types = {part.type for part in persisted.parts}
    assert "data-status" not in part_types


@pytest.mark.anyio
async def test_run_turn_validation_failure_does_not_persist() -> None:
    grounded = GroundedAnswer(
        answer="Bad answer without markers.",
        citations=[
            Citation(
                citation_index=1,
                chunk_id=uuid.uuid4(),
                excerpt="missing from registry",
            )
        ],
    )
    user_message = UIMessage(role="user", parts=[TextPart(text="Question")])

    with (
        patch("app.chat.orchestrator.run_document_agent", return_value=grounded),
        patch("app.chat.streaming.append_grounded_turn", AsyncMock()) as mock_persist,
    ):
        events = [
            event
            async for event in run_turn(
                session=MagicMock(),
                thread_id=uuid.uuid4(),
                user=CurrentUser(
                    id=str(uuid.uuid4()),
                    email="a@example.com",
                    last_sign_in_at=None,
                ),
                user_message=user_message,
                retriever=MagicMock(),
            )
        ]

    assert any('"type":"error"' in event for event in events)
    mock_persist.assert_not_awaited()


@pytest.mark.anyio
async def test_run_turn_retries_once_after_validation_failure() -> None:
    passage = _passage()
    invalid = GroundedAnswer(
        answer="Bad citation [1].",
        citations=[
            Citation(
                citation_index=1,
                chunk_id=uuid.uuid4(),
                excerpt="not registered",
            )
        ],
    )
    valid = GroundedAnswer(
        answer="Azure grew [1].",
        citations=[
            Citation(
                citation_index=1,
                chunk_id=passage.chunk_id,
                excerpt="Azure revenue increased 29%.",
            )
        ],
    )
    user_message = UIMessage(role="user", parts=[TextPart(text="Azure growth?")])
    attempts = 0

    def fake_run(query: str, deps) -> GroundedAnswer:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return invalid
        deps.registry.register(passage)
        return valid

    fake_validator = MagicMock()
    fake_validator.validate = AsyncMock(
        side_effect=[
            ValidationResult(ok=False, error="Citation references chunk x that was not retrieved."),
            ValidationResult(ok=True),
        ]
    )

    with (
        patch("app.chat.orchestrator.run_document_agent", fake_run),
        patch("app.chat.orchestrator.GroundingValidator", return_value=fake_validator),
        patch("app.chat.streaming.append_grounded_turn", AsyncMock()) as mock_persist,
    ):
        events = [
            event
            async for event in run_turn(
                session=MagicMock(),
                thread_id=uuid.uuid4(),
                user=CurrentUser(
                    id=str(uuid.uuid4()),
                    email="a@example.com",
                    last_sign_in_at=None,
                ),
                user_message=user_message,
                retriever=MagicMock(),
            )
        ]

    assert attempts == 2
    assert fake_validator.validate.await_count == 2
    assert any('"stage":"retrying"' in event for event in events)
    assert any('"type":"text-delta"' in event for event in events)
    mock_persist.assert_awaited_once()
