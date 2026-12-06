"""Free LLM providers: Gemini (Google AI Studio), Groq, or any OpenAI-compatible API.

Each provider is tried in the order given in config.yaml. Keys come from
environment variables so they never live in the repo:

    GEMINI_API_KEY
    GROQ_API_KEY
    OPENAI_COMPAT_BASE_URL / OPENAI_COMPAT_API_KEY / OPENAI_COMPAT_MODEL
        (e.g. OpenRouter free models, or a local Ollama: http://localhost:11434/v1)
"""
from __future__ import annotations

import json
import os
import re
import time

import requests

TIMEOUT = 90


class LLMError(RuntimeError):
    pass


def _extract_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            return json.loads(text[start : end + 1])
        raise


def _gemini(prompt: str, model: str, temperature: float) -> str:
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise LLMError("GEMINI_API_KEY not set")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    # Newer Gemini models (3.6+) no longer accept temperature/top_p/top_k, so none are sent.
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    r = requests.post(url, json=body, headers={"x-goog-api-key": key}, timeout=TIMEOUT)
    if r.status_code == 400:  # retry with the plainest possible request
        body.pop("generationConfig")
        r = requests.post(url, json=body, headers={"x-goog-api-key": key}, timeout=TIMEOUT)
    if r.status_code != 200:
        raise LLMError(f"Gemini {r.status_code}: {r.text[:300]}")
    data = r.json()
    try:
        parts = data["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError):
        raise LLMError(f"Gemini returned no text: {str(data)[:300]}")
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


def _openai_compat(prompt: str, base: str, key: str | None, model: str, temperature: float) -> str:
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    body = {
        "model": model,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": "You reply with one valid JSON object and nothing else."},
            {"role": "user", "content": prompt},
        ],
        "response_format": {"type": "json_object"},
    }
    url = base.rstrip("/") + "/chat/completions"
    r = requests.post(url, json=body, headers=headers, timeout=TIMEOUT)
    if r.status_code == 400:  # some models reject JSON mode or temperature
        body.pop("response_format", None)
        body.pop("temperature", None)
        r = requests.post(url, json=body, headers=headers, timeout=TIMEOUT)
    if r.status_code != 200:
        raise LLMError(f"{base} {r.status_code}: {r.text[:300]}")
    return r.json()["choices"][0]["message"]["content"]


def ask_json(prompt: str, cfg: dict, temperature: float = 0.9) -> dict:
    """Ask the first working provider for a JSON object."""
    errors = []
    for name in cfg["llm"]["providers"]:
        for attempt in range(2):
            try:
                if name == "gemini":
                    text = _gemini(prompt, cfg["llm"]["gemini_model"], temperature)
                elif name == "groq":
                    key = os.getenv("GROQ_API_KEY")
                    if not key:
                        raise LLMError("GROQ_API_KEY not set")
                    text = _openai_compat(prompt, "https://api.groq.com/openai/v1", key,
                                          cfg["llm"]["groq_model"], temperature)
                elif name == "openai_compat":
                    base = os.getenv("OPENAI_COMPAT_BASE_URL")
                    model = os.getenv("OPENAI_COMPAT_MODEL")
                    if not base or not model:
                        raise LLMError("OPENAI_COMPAT_BASE_URL / OPENAI_COMPAT_MODEL not set")
                    text = _openai_compat(prompt, base, os.getenv("OPENAI_COMPAT_API_KEY"), model, temperature)
                else:
                    raise LLMError(f"unknown provider {name}")
                result = _extract_json(text)
                print(f"[llm] answered by {name}")
                return result
            except LLMError as e:
                errors.append(f"{name}: {e}")
                if "not set" in str(e):
                    break  # no point retrying a provider with no key
                time.sleep(4)
            except (json.JSONDecodeError, requests.RequestException, KeyError) as e:
                errors.append(f"{name}: {type(e).__name__}: {e}")
                time.sleep(4)
    raise LLMError("All LLM providers failed:\n  " + "\n  ".join(errors))
