import pytest

from core import db


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    """Every test gets its own empty database, and never touches real data."""
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("USE_FAKE_RECOMMEND", "1")
    monkeypatch.setenv("SITE_STATS_PATH", str(tmp_path / "site_stats.json"))
    monkeypatch.setenv("PREFERENCE_CACHE_PATH", str(tmp_path / "preference_terms.json"))
    # Tests must never reach a real AI or search service, even with keys in .env.
    for key in ("LLM_API_KEY", "FALLBACK_LLM_API_KEY", "TAVILY_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    db.reset_engine()
    db.init_db()
    yield
    db.reset_engine()
