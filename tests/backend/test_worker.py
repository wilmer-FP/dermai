import pytest

from app import worker
from app.core.config import Settings


@pytest.mark.parametrize("url", [None, "sqlite:////tmp/dermai.db"])
def test_the_worker_needs_postgresql(url, monkeypatch, caplog):
    settings = Settings(_env_file=None, database_url=url)
    monkeypatch.setattr(worker, "get_settings", lambda: settings)
    monkeypatch.setattr(worker, "setup_logging", lambda _: None)

    assert worker.main() == 1
    assert "necesita PostgreSQL" in caplog.text
