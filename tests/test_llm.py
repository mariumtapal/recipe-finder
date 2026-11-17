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


# ---------------------------------------------------------------- native tool calls
from types import SimpleNamespace  # noqa: E402


class SearchArgs(BaseModel):
    query: str
    reason: str


class StopArgs(BaseModel):
    reason: str


TOOLS = [
    llm.ToolSpec("search_recipes", "Search again.", SearchArgs),
    llm.ToolSpec("stop", "Stop searching.", StopArgs),
]


def _reply(*calls, content=None):
    tool_calls = [SimpleNamespace(function=SimpleNamespace(name=n, arguments=a)) for n, a in calls] or None
    msg = SimpleNamespace(tool_calls=tool_calls, content=content)
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


def _fake_openai(monkeypatch, replies_by_provider):
    """Patch OpenAI so each provider (by api_key) returns its scripted reply or raises."""
    sent = []

    class FakeClient:
        def __init__(self, api_key, base_url, **kw):
            self.key = api_key
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

        def create(self, **kw):
            sent.append((self.key, kw))
            reply = replies_by_provider[self.key]
            if isinstance(reply, Exception):
                raise reply
            return reply

    monkeypatch.setattr(llm, "OpenAI", FakeClient)
    monkeypatch.setenv("LLM_API_KEY", "main")
    monkeypatch.setenv("LLM_MODEL", "m1")
    return sent


def test_tool_schema_comes_from_the_pydantic_model():
    s = llm.ToolSpec("search_recipes", "Search again.", SearchArgs).schema()
    assert s["type"] == "function" and s["function"]["name"] == "search_recipes"
    assert set(s["function"]["parameters"]["properties"]) == {"query", "reason"}


def test_chat_tools_returns_validated_call_and_requires_a_tool(monkeypatch):
    monkeypatch.delenv("FALLBACK_LLM_API_KEY", raising=False)
    sent = _fake_openai(monkeypatch, {"main": _reply(("search_recipes", '{"query": "quick salmon recipe", "reason": "too slow"}'))})
    name, args = llm.chat_tools([{"role": "user", "content": "x"}], TOOLS)
    assert name == "search_recipes" and args.query == "quick salmon recipe"
    kw = sent[0][1]
    assert kw["tool_choice"] == "required"
    assert [t["function"]["name"] for t in kw["tools"]] == ["search_recipes", "stop"]


@pytest.mark.parametrize(
    "bad_reply",
    [
        _reply(content="I think you should search again."),  # prose, no tool call
        _reply(("delete_everything", "{}")),  # a tool we never offered
        _reply(("search_recipes", '{"reason": "missing query"}')),  # invalid arguments
    ],
)
def test_chat_tools_rejects_bad_calls(monkeypatch, bad_reply):
    monkeypatch.delenv("FALLBACK_LLM_API_KEY", raising=False)
    _fake_openai(monkeypatch, {"main": bad_reply})
    with pytest.raises(llm.LLMError):
        llm.chat_tools([{"role": "user", "content": "x"}], TOOLS)


def test_chat_tools_falls_back_to_second_provider(monkeypatch):
    monkeypatch.setenv("FALLBACK_LLM_API_KEY", "backup")
    _fake_openai(monkeypatch, {"main": RuntimeError("rate limited"), "backup": _reply(("stop", '{"reason": "done"}'))})
    name, args = llm.chat_tools([{"role": "user", "content": "x"}], TOOLS)
    assert name == "stop" and args.reason == "done"


def test_clients_ask_for_gzip_not_brotli(monkeypatch):
    """Old brotli libraries crash on Brotli replies (seen with Groq), so never accept them."""
    created = []
    monkeypatch.setattr(llm, "OpenAI", lambda **kw: created.append(kw) or None)
    llm._client({"api_key": "k", "base_url": "u"})
    assert created[0]["default_headers"]["Accept-Encoding"] == "gzip, deflate"
