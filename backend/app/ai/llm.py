"""Configurable LLM provider layer.

Providers: anthropic (Claude Messages API over HTTP), ollama (local), mock (tests), none (deterministic only).
`LLM_PROVIDER=auto` picks anthropic when ANTHROPIC_API_KEY is set, else ollama when reachable, else none.
All providers expose:
  complete(system, messages, json_schema=None) -> str
  chat_with_tools(system, messages, tools) -> LLMTurn(text, tool_calls)
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import get_settings

logger = logging.getLogger("tenderlens.llm")


@dataclass
class ToolCall:
    name: str
    arguments: dict
    id: str = ""


@dataclass
class LLMTurn:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw: Any = None


class LLMUnavailable(RuntimeError):
    pass


class BaseLLM:
    name = "base"
    available = True

    def complete(self, system: str, messages: list[dict], json_schema: dict | None = None, max_tokens: int = 1500) -> str:
        raise NotImplementedError

    def chat_with_tools(self, system: str, messages: list[dict], tools: list[dict], max_tokens: int = 1200) -> LLMTurn:
        raise NotImplementedError

    def complete_json(self, system: str, prompt: str, schema: dict, max_tokens: int = 2000) -> dict:
        txt = self.complete(system, [{"role": "user", "content": prompt}], json_schema=schema, max_tokens=max_tokens)
        return parse_json_loose(txt)


def parse_json_loose(txt: str) -> dict:
    txt = (txt or "").strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?", "", txt).rstrip("`").strip()
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", txt, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                pass
    return repair_truncated_json(txt)


def repair_truncated_json(txt: str) -> dict:
    """Recover what a model wrote before it hit its token limit (small local models sometimes loop until cut off).

    Keeps the complete top-level string fields and every array element that was fully written; drops the rest.
    """
    if not txt or not txt.lstrip().startswith("{"):
        return {}
    out: dict = {}
    for m in re.finditer(r'"(summary|scope_summary)"\s*:\s*"((?:[^"\\]|\\.)*)"', txt):
        try:
            out[m.group(1)] = json.loads(f'"{m.group(2)}"')
        except json.JSONDecodeError:
            pass
    if "summary" not in out:  # cut off inside the summary itself: keep its complete sentences
        m = re.search(r'"summary"\s*:\s*"((?:[^"\\]|\\.)*)$', txt, re.S)
        if m:
            cut = m.group(1)[: m.group(1).rfind(". ") + 1]
            if len(cut) > 40:
                try:
                    out["summary"] = json.loads(f'"{cut}"')
                except json.JSONDecodeError:
                    pass
    m = re.search(r'"items"\s*:\s*\[', txt)
    if m:
        items, depth, start, in_str, esc = [], 0, None, False, False
        for i in range(m.end(), len(txt)):
            c = txt[i]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
                continue
            if c == '"':
                in_str = True
            elif c == "{":
                depth += 1
                start = i if depth == 1 else start
            elif c == "}":
                depth -= 1
                if depth == 0 and start is not None:
                    try:
                        items.append(json.loads(txt[start:i + 1]))
                    except json.JSONDecodeError:
                        pass
            elif c == "]" and depth == 0:
                break
        out["items"] = items
    return out


class NoLLM(BaseLLM):
    name = "none"
    available = False

    def complete(self, system, messages, json_schema=None, max_tokens=1500):
        raise LLMUnavailable("No LLM provider configured")

    def chat_with_tools(self, system, messages, tools, max_tokens=1200):
        raise LLMUnavailable("No LLM provider configured")


class OllamaLLM(BaseLLM):
    name = "ollama"

    def __init__(self, url: str, model: str, timeout: int):
        self.url, self.model, self.timeout = url.rstrip("/"), model, timeout

    def _chat(self, payload: dict) -> dict:
        r = httpx.post(f"{self.url}/api/chat", json=payload, timeout=self.timeout)
        r.raise_for_status()
        return r.json()

    def complete(self, system, messages, json_schema=None, max_tokens=1500):
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, *messages],
            "stream": False,
            "options": {"temperature": 0.1, "num_predict": max_tokens, "num_ctx": 8192, "repeat_penalty": 1.18, "repeat_last_n": 256},
        }
        if json_schema:
            payload["format"] = json_schema
        return self._chat(payload).get("message", {}).get("content", "")

    def chat_with_tools(self, system, messages, tools, max_tokens=1200):
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, *messages],
            "tools": [{"type": "function", "function": t} for t in tools],
            "stream": False,
            "options": {"temperature": 0.1, "num_predict": max_tokens, "num_ctx": 8192},
        }
        data = self._chat(payload)
        msg = data.get("message", {})
        calls = []
        for i, c in enumerate(msg.get("tool_calls") or []):
            fn = c.get("function", {})
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                args = parse_json_loose(args)
            calls.append(ToolCall(name=fn.get("name", ""), arguments=args, id=f"call_{i}"))
        return LLMTurn(text=msg.get("content", ""), tool_calls=calls, raw=data)


class AnthropicLLM(BaseLLM):
    """Claude via the Messages API (plain HTTP so no SDK pin is needed)."""

    name = "anthropic"
    API = "https://api.anthropic.com/v1/messages"

    def __init__(self, api_key: str, model: str, timeout: int):
        self.api_key, self.model, self.timeout = api_key, model, timeout

    def _post(self, body: dict) -> dict:
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        for attempt in range(3):
            r = httpx.post(self.API, json=body, headers=headers, timeout=self.timeout)
            if r.status_code in (429, 529) and attempt < 2:
                time.sleep(2 * (attempt + 1))
                continue
            r.raise_for_status()
            return r.json()
        raise LLMUnavailable("Anthropic API busy")

    @staticmethod
    def _convert(messages: list[dict]) -> list[dict]:
        out = []
        for m in messages:
            role = m["role"]
            if role == "tool":
                out.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": m.get("tool_call_id", ""), "content": m["content"]}]})
            elif role == "assistant" and m.get("tool_calls"):
                blocks = [{"type": "text", "text": m["content"]}] if m.get("content") else []
                for c in m["tool_calls"]:
                    blocks.append({"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["arguments"]})
                out.append({"role": "assistant", "content": blocks})
            else:
                out.append({"role": role, "content": m["content"]})
        return out

    def complete(self, system, messages, json_schema=None, max_tokens=1500):
        body: dict = {"model": self.model, "max_tokens": max_tokens, "system": system, "messages": self._convert(messages)}
        if json_schema:
            # Structured output via a forced tool call: the input must match the schema.
            body["tools"] = [{"name": "emit", "description": "Return the structured result.", "input_schema": json_schema}]
            body["tool_choice"] = {"type": "tool", "name": "emit"}
            data = self._post(body)
            for block in data.get("content", []):
                if block.get("type") == "tool_use":
                    return json.dumps(block.get("input", {}))
            return "{}"
        data = self._post(body)
        return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")

    def chat_with_tools(self, system, messages, tools, max_tokens=1200):
        body = {
            "model": self.model, "max_tokens": max_tokens, "system": system, "messages": self._convert(messages),
            "tools": [{"name": t["name"], "description": t.get("description", ""), "input_schema": t["parameters"]} for t in tools],
        }
        data = self._post(body)
        text, calls = "", []
        for b in data.get("content", []):
            if b.get("type") == "text":
                text += b.get("text", "")
            elif b.get("type") == "tool_use":
                calls.append(ToolCall(name=b["name"], arguments=b.get("input", {}), id=b.get("id", "")))
        return LLMTurn(text=text, tool_calls=calls, raw=data)


class MockLLM(BaseLLM):
    """Deterministic provider for tests: echoes the most relevant context sentence."""

    name = "mock"

    def complete(self, system, messages, json_schema=None, max_tokens=1500):
        if json_schema:
            return "{}"
        last = messages[-1]["content"] if messages else ""
        m = re.search(r"\[(?:S|source )?(\d+)\][^\n]*\n(.+)", last)
        if m:
            return f"{m.group(2)[:300].strip()} [{m.group(1)}]"
        return "Mock answer."

    def chat_with_tools(self, system, messages, tools, max_tokens=1200):
        return LLMTurn(text="")


_cache: dict[str, tuple[float, BaseLLM]] = {}


def ollama_reachable(url: str) -> bool:
    try:
        r = httpx.get(f"{url.rstrip('/')}/api/tags", timeout=2)
        return r.status_code == 200
    except Exception:
        return False


def get_llm(force: str | None = None) -> BaseLLM:
    s = get_settings()
    choice = (force or s.llm_provider or "auto").lower()
    key = choice
    now = time.time()
    if key in _cache and now - _cache[key][0] < 60:
        return _cache[key][1]
    llm: BaseLLM
    if choice == "mock":
        llm = MockLLM()
    elif choice == "none":
        llm = NoLLM()
    elif choice == "anthropic" or (choice == "auto" and s.anthropic_api_key):
        llm = AnthropicLLM(s.anthropic_api_key, s.anthropic_model, s.llm_timeout_seconds) if s.anthropic_api_key else NoLLM()
    elif choice in ("ollama", "auto"):
        llm = OllamaLLM(s.ollama_url, s.ollama_model, s.llm_timeout_seconds) if ollama_reachable(s.ollama_url) else NoLLM()
    else:
        llm = NoLLM()
    _cache[key] = (now, llm)
    return llm


def provider_status() -> dict:
    s = get_settings()
    llm = get_llm()
    return {
        "configured": s.llm_provider,
        "active": llm.name,
        "available": llm.available,
        "model": getattr(llm, "model", None),
        "anthropic_key_set": bool(s.anthropic_api_key),
        "ollama_reachable": ollama_reachable(s.ollama_url),
    }
