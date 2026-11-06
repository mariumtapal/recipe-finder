import pytest
from pydantic import BaseModel

from core import llm


class Queries(BaseModel):
    queries: list[str]


def test_extract_json_strips_fences():
    assert llm.extract_json('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert llm.extract_json('{"a": 1}') == '{"a": 1}'


def test_chat_json_parses_fenced_reply(monkeypatch):
    monkeypatch.setattr(llm, "chat", lambda msgs, **kw: '```json\n{"queries": ["a", "b"]}\n```')
    assert llm.chat_json([{"role": "user", "content": "x"}], Queries).queries == ["a", "b"]


def test_chat_json_retries_once_then_succeeds(monkeypatch):
    replies = iter(["not json", '{"queries": ["ok"]}'])
    monkeypatch.setattr(llm, "chat", lambda msgs, **kw: next(replies))
    assert llm.chat_json([{"role": "user", "content": "x"}], Queries).queries == ["ok"]


def test_chat_json_gives_up_after_two_bad_replies(monkeypatch):
    monkeypatch.setattr(llm, "chat", lambda msgs, **kw: "nope")
    with pytest.raises(llm.LLMError):
        llm.chat_json([{"role": "user", "content": "x"}], Queries)


def test_chat_without_config_raises_clear_error(monkeypatch):
    for k in ("LLM_API_KEY", "FALLBACK_LLM_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(llm.LLMError, match="No LLM configured"):
        llm.chat([{"role": "user", "content": "hi"}])
