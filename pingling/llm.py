"""Strictly local OpenAI-compatible LLM client (LM Studio / Ollama / llama.cpp).

v0.4.0: Lean, clock-aware prompting with a lightweight 2-step <think> CoT flow
(1. react naturally in context, 2. optionally weave hint words without forcing it).
Python strips <think>...</think> and handles all Russian replacement deterministically.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from pingling.models import AppSettings, LLMProbeResult, MemoryExtractionResult

_THINK_RE = re.compile(r"<think>.*?</think>", flags=re.DOTALL | re.IGNORECASE)
_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", flags=re.DOTALL | re.IGNORECASE)
_LEADING_LABEL_RE = re.compile(
    r"^\s*(?:\*{0,2}(?:message|reply|response|final message|whatsapp message)\s*:\s*\*{0,2}\s*)+",
    flags=re.IGNORECASE,
)
_BRACKET_PLACEHOLDER_RE = re.compile(
    r"\s*\[(?:briefly|insert|add|mention|your|topic|optional|if applicable|placeholder)[^\]]*\]",
    flags=re.IGNORECASE,
)
_LOOPBACK = frozenset({"localhost", "127.0.0.1", "::1", "[::1]"})


class LLMUnavailableError(RuntimeError):
    """Raised when the configured local LLM server cannot be reached or fails."""


def normalize_base_url(base_url: str) -> str:
    url = base_url.strip().rstrip("/")
    if url.endswith("/v1"):
        url = url[:-3]
    return url


def _api_base_url(base_url: str) -> str:
    """Return the exact base prefix for `/models` and `/chat/completions`."""
    url = base_url.strip().rstrip("/")
    # Gemini OpenAI-compatibility endpoint ends in `/v1beta/openai` (no trailing `/v1`)
    if url.endswith("/openai") or url.endswith("/v1"):
        return url
    return f"{url}/v1"


def _is_loopback(url: str) -> bool:
    return (urlparse(url).hostname or "").lower() in _LOOPBACK


def extract_json_object(raw_text: str) -> dict[str, Any]:
    cleaned = _THINK_RE.sub("", raw_text).strip()
    fence = _FENCE_RE.search(cleaned)
    if fence:
        cleaned = fence.group(1).strip()
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        parsed = json.loads(cleaned[start : end + 1])
        if isinstance(parsed, dict):
            return parsed
    raise ValueError(f"Expected JSON object in LLM output, got: {cleaned[:180]!r}")


def strip_reasoning(raw_text: str) -> str:
    cleaned = _THINK_RE.sub("", raw_text).strip()
    # Guard against unclosed <think> tags on truncated small-model outputs
    if "<think>" in cleaned.lower():
        idx = cleaned.lower().find("<think>")
        cleaned = cleaned[:idx].strip()
    # Strip markdown/label wrappers small models sometimes emit (e.g. "**Message:**")
    cleaned = _LEADING_LABEL_RE.sub("", cleaned).strip()
    # Strip leaked instruction placeholders (e.g. "[briefly mention a relevant topic...]")
    cleaned = _BRACKET_PLACEHOLDER_RE.sub("", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    # Strip accidental wrapping straight quotes around the whole message
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] == '"':
        cleaned = cleaned[1:-1].strip()
    return cleaned


def probe_endpoint(base_url: str, api_key: str = "local", timeout: float = 2.5) -> LLMProbeResult:
    norm = normalize_base_url(base_url)
    api_base = _api_base_url(norm)
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    t0 = time.perf_counter()
    try:
        with httpx.Client(trust_env=not _is_loopback(norm), timeout=timeout) as client:
            resp = client.get(f"{api_base}/models", headers=headers)
            latency = round((time.perf_counter() - t0) * 1000.0, 1)
            resp.raise_for_status()
            data = resp.json()
            models = [str(m["id"]) for m in data.get("data", []) if isinstance(m, dict) and m.get("id")]
            return LLMProbeResult(reachable=True, base_url=norm, models=models, latency_ms=latency)
    except Exception as exc:
        return LLMProbeResult(reachable=False, base_url=norm, models=[], error=str(exc))


MEMORY_SCHEMA: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "pingling_memory_extract",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "new_facts": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["new_facts"],
            "additionalProperties": False,
        },
    },
}


class LocalLLMClient:
    def __init__(self, settings: AppSettings, transport: httpx.BaseTransport | None = None) -> None:
        self.settings = settings
        self.base_url = normalize_base_url(settings.llm_base_url)
        self._transport = transport
        self.last_call_meta: dict[str, Any] = {}

    def _client(self) -> httpx.Client:
        return httpx.Client(
            trust_env=not _is_loopback(self.base_url),
            timeout=self.settings.llm_timeout_sec,
            transport=self._transport,
        )

    def _headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.settings.llm_api_key or 'local'}",
        }

    def _chat(
        self,
        messages: list[dict[str, str]],
        temperature: float,
        response_format: dict[str, Any] | None = None,
        use_penalties: bool = False,
    ) -> str:
        url = f"{_api_base_url(self.base_url)}/chat/completions"
        body: dict[str, Any] = {
            "model": self.settings.llm_model,
            "messages": messages,
            "temperature": temperature,
        }
        if response_format is not None:
            body["response_format"] = response_format
        if use_penalties:
            body["presence_penalty"] = 0.3
            body["frequency_penalty"] = 0.2
        try:
            with self._client() as client:
                resp = client.post(url, headers=self._headers(), json=body)
                if resp.status_code in (400, 422) and use_penalties:
                    body.pop("presence_penalty", None)
                    body.pop("frequency_penalty", None)
                    resp = client.post(url, headers=self._headers(), json=body)
                if resp.status_code in (400, 422) and response_format and response_format.get("type") == "json_schema":
                    body["response_format"] = {"type": "json_object"}
                    resp = client.post(url, headers=self._headers(), json=body)
                resp.raise_for_status()
                return str(resp.json()["choices"][0]["message"]["content"])
        except httpx.HTTPError as exc:
            raise LLMUnavailableError(
                f"Local LLM server at {self.base_url} is unreachable or returned an error: {exc}"
            ) from exc

    def _chat_json(self, messages: list[dict[str, str]], schema: dict[str, Any]) -> dict[str, Any]:
        raw = self._chat(messages, temperature=0.0, response_format=schema)
        try:
            return extract_json_object(raw)
        except Exception:
            repair = list(messages) + [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": "Return ONLY a valid raw JSON object matching the schema."},
            ]
            return extract_json_object(self._chat(repair, temperature=0.0, response_format=schema))

    def persona_reply_english(
        self,
        persona: dict[str, Any],
        user_bio: dict[str, Any],
        memory_facts: list[str],
        history: list[dict[str, Any]],
        hint_english_words: list[str],
        time_context: str = "",
        gap_context: str = "",
        silence_note: str = "",
        is_proactive: bool = False,
        ask_user_to_ask: bool = False,
        require_one_hint: bool = False,
    ) -> str:
        """Generate a natural, context-aware English WhatsApp reply using lean 2-step CoT."""
        memory_block = "\n".join(f"- {f}" for f in memory_facts) if memory_facts else "- (none yet)"
        hints_line = ", ".join(f'"{w}"' for w in hint_english_words) if hint_english_words else "(none)"

        ctx_lines = [line for line in (time_context, gap_context, silence_note) if line]
        ctx_block = ("\n".join(f"- {line}" for line in ctx_lines) + "\n") if ctx_lines else ""

        extra = ""
        if is_proactive:
            extra += "- You are texting Hambam first during your day — keep it brief and grounded.\n"
        if ask_user_to_ask:
            extra += "- Naturally leave room for Hambam to ask you a question.\n"

        if require_one_hint and hint_english_words:
            hint_rule = f"2. Include at least ONE of these exact English words/phrases naturally in your reply: {hints_line}.\n"
        else:
            hint_rule = f"2. Optional words: {hints_line}. Only include 1–2 if they fit your natural reply *without forcing it*. Zero is completely fine.\n"

        user_name = user_bio.get("name", "Hambam")
        persona_name = persona.get("name", "")
        sys_prompt = (
            f"{persona['system_prompt']}\n"
            f"You are {persona_name}. You are texting {user_name} ({user_bio.get('age', 26)}, "
            f"{user_bio.get('role', 'visiting PhD researcher at St. Petersburg University')}). "
            f"Never call {user_name} by your own name ({persona_name}).\n"
            f"Now:\n{ctx_block}"
            f"Memory & open plans:\n{memory_block}\n\n"
            "Rules (100% fluent ENGLISH only — no Russian or Cyrillic):\n"
            "1. Think briefly inside <think>...</think>: react to what they actually said, mind the time/situation, stay in character.\n"
            f"{hint_rule}"
            "3. Output ONLY plain WhatsApp message text (1–3 short sentences). No **Message:** labels, no markdown, no [brackets] or placeholders, no outer quotes."
            + (f"\n{extra}" if extra else "")
        )

        messages: list[dict[str, str]] = [{"role": "system", "content": sys_prompt}]
        for m in history[-14:]:
            if m["sender"] == "system_event":
                continue
            role = "user" if m["sender"] == "user" else "assistant"
            messages.append({"role": role, "content": str(m["text"])})
        if is_proactive and (not history or history[-1]["sender"] != "user"):
            messages.append(
                {
                    "role": "user",
                    "content": "[Send Hambam a short spontaneous WhatsApp message in pure English.]",
                }
            )
        t0 = time.perf_counter()
        raw = self._chat(messages, temperature=self.settings.llm_temperature, use_penalties=True)
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        low_raw = raw.lower()
        had_think = "<think>" in low_raw
        unclosed_think = had_think and ("</think>" not in low_raw)
        cleaned = strip_reasoning(raw)
        self.last_call_meta = {
            "model": self.settings.llm_model,
            "latency_ms": latency_ms,
            "had_think": had_think,
            "unclosed_think": unclosed_think,
            "raw_len": len(raw),
            "clean_len": len(cleaned),
        }
        return cleaned

    def extract_memory(
        self,
        persona: dict[str, Any],
        recent_messages: list[dict[str, Any]],
        existing_facts: list[str],
    ) -> list[str]:
        transcript = "\n".join(
            f"{'Hambam' if m['sender'] == 'user' else persona['name']}: {m['text']}"
            for m in recent_messages[-10:]
            if m["sender"] in ("user", "persona")
        )
        sys_prompt = (
            "Extract 0 to 3 concise durable facts or open plans/threads from this chat "
            "(e.g., preferences, news, upcoming meetings, shared plans). "
            "Skip greetings and duplicates. Return JSON: {\"new_facts\": [\"...\"]}."
        )
        parsed = self._chat_json(
            [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": json.dumps({"existing_facts": existing_facts, "recent_conversation": transcript}, ensure_ascii=False)},
            ],
            schema=MEMORY_SCHEMA,
        )
        return MemoryExtractionResult.model_validate(parsed).new_facts
