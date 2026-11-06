"""The ONLY place the app talks to an LLM.

Uses the OpenAI-compatible API that Gemini, Groq, OpenRouter, etc. all offer,
so switching provider = changing .env. If the primary provider errors (rate
limit, outage), the optional FALLBACK_LLM_* provider is tried automatically.
"""
import json
import os
import re
from typing import TypeVar

from openai import OpenAI
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    pass


def _providers() -> list[dict]:
    found = []
    for prefix in ("LLM", "FALLBACK_LLM"):
        key = os.getenv(f"{prefix}_API_KEY")
        if key:
            found.append(
                {
                    "name": prefix,
                    "api_key": key,
                    "base_url": os.getenv(f"{prefix}_BASE_URL") or None,
                    "model": os.getenv(f"{prefix}_MODEL", ""),
                }
            )
    return found


def chat(messages: list[dict], *, temperature: float = 0.3) -> str:
    """Send chat messages, return the reply text. Falls back across providers."""
    providers = _providers()
    if not providers:
        raise LLMError("No LLM configured. Set LLM_API_KEY, LLM_BASE_URL and LLM_MODEL in .env")
    errors = []
    for p in providers:
        try:
            client = OpenAI(api_key=p["api_key"], base_url=p["base_url"])
            resp = client.chat.completions.create(
                model=p["model"], messages=messages, temperature=temperature
            )
            return resp.choices[0].message.content or ""
        except Exception as e:  # rate limit, network, wrong model name... try the next one
            errors.append(f"{p['name']}: {e}")
    raise LLMError("All LLM providers failed:\n" + "\n".join(errors))


def extract_json(text: str) -> str:
    """Strip markdown code fences that models often wrap around JSON."""
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    return (fenced.group(1) if fenced else text).strip()


def chat_json(messages: list[dict], schema: type[T], *, temperature: float = 0.0) -> T:
    """Ask for JSON matching a Pydantic model and return a validated instance.
    Retries once, telling the model what was wrong."""
    system = {
        "role": "system",
        "content": (
            "Respond with ONLY valid JSON matching this JSON schema. "
            "No prose and no markdown fences.\n" + json.dumps(schema.model_json_schema())
        ),
    }
    msgs = [system, *messages]
    last_error: Exception | None = None
    for _ in range(2):
        text = chat(msgs, temperature=temperature)
        try:
            return schema.model_validate_json(extract_json(text))
        except ValueError as e:  # pydantic's ValidationError is a ValueError
            last_error = e
            msgs = msgs + [
                {"role": "assistant", "content": text},
                {"role": "user", "content": f"That was not valid ({e}). Return only corrected JSON."},
            ]
    raise LLMError(f"Could not get valid JSON from the model: {last_error}")
