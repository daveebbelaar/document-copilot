from unittest.mock import MagicMock, patch

from app.config import settings
from app.database import session


def test_engine_checks_pooled_connections_before_use(monkeypatch) -> None:
    monkeypatch.setattr(session, "_engine", None)
    monkeypatch.setattr(session, "_session_factory", None)
    engine = MagicMock()

    with patch("app.database.session.create_engine", return_value=engine) as create_engine:
        assert session.get_engine() is engine

    create_engine.assert_called_once_with(
        settings.app_database_url,
        pool_pre_ping=True,
    )
