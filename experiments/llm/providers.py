"""LLM providers (standard library only): Gemini REST, OpenAI-compatible (Ollama, llama.cpp, vLLM, ...), mock, and a record/replay cache."""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path


class ProviderError(RuntimeError):
    pass


class CacheMiss(ProviderError):
    pass


@dataclass
class Completion:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class Meter:
    """Counts real API calls, cache hits and tokens; enforces an optional call budget."""
    calls: int = 0
    cache_hits: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: float = 0.0
    max_calls: int | None = None

    def snapshot(self) -> dict:
        return {"calls": self.calls, "cache_hits": self.cache_hits, "prompt_tokens": self.prompt_tokens,
                "completion_tokens": self.completion_tokens, "seconds": round(self.seconds, 2)}


def post_json(url: str, payload: dict, headers: dict, timeout: float = 1800, opener=None, sleep=time.sleep, tries: int = 6) -> dict:
    """POST JSON with exponential backoff on 429/5xx and network errors."""
    opener = opener or urllib.request.urlopen
    data, delay = json.dumps(payload).encode("utf-8"), 1.0
    for attempt in range(tries):
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **headers}, method="POST")
        try:
            with opener(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:500] if hasattr(e, "read") else ""
            if e.code in (429, 500, 502, 503, 504) and attempt < tries - 1:
                ra = e.headers.get("Retry-After") if e.headers else None
                wait = float(ra) if ra and ra.replace(".", "", 1).isdigit() else (max(delay, 10.0) if e.code == 429 else delay)
                sleep(min(wait, 90.0))
                delay *= 2
                continue
            raise ProviderError(f"HTTP {e.code}: {body}") from None
        except urllib.error.URLError as e:
            if attempt < tries - 1:
                sleep(delay)
                delay *= 2
                continue
            raise ProviderError(f"network error: {e.reason}") from None
    raise ProviderError("retries exhausted")


class GeminiProvider:
    name = "gemini"

    def __init__(self, model: str, api_key: str | None = None, base_url: str = "https://generativelanguage.googleapis.com/v1beta",
                 opener=None, sleep=time.sleep) -> None:
        self.model, self.base_url, self._opener, self._sleep = model, base_url.rstrip("/"), opener, sleep
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not self.api_key:
            raise ProviderError("set the GEMINI_API_KEY environment variable (create a key in Google AI Studio)")

    def build_request(self, system: str, user: str, temperature: float, seed, json_mode: bool) -> dict:
        gen = {"temperature": temperature}
        if json_mode:
            gen["responseMimeType"] = "application/json"
        if seed is not None:
            gen["seed"] = int(seed)
        return {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}], "generationConfig": gen}

    def complete(self, system: str, user: str, *, temperature: float = 0.0, seed=None, json_mode: bool = True) -> Completion:
        url = f"{self.base_url}/models/{self.model}:generateContent"
        headers = {"x-goog-api-key": self.api_key}
        payload = self.build_request(system, user, temperature, seed, json_mode)
        try:
            data = post_json(url, payload, headers, opener=self._opener, sleep=self._sleep)
        except ProviderError as e:
            if seed is not None and "400" in str(e) and "seed" in str(e).lower():
                payload["generationConfig"].pop("seed", None)
                data = post_json(url, payload, headers, opener=self._opener, sleep=self._sleep)
            else:
                raise
        cands = data.get("candidates") or []
        if not cands:
            raise ProviderError(f"no candidates returned (blocked?): {str(data)[:300]}")
        text = "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []))
        u = data.get("usageMetadata", {})
        return Completion(text, u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0))


class OpenAICompatProvider:
    name = "openai-compatible"

    def __init__(self, model: str, base_url: str = "http://localhost:11434/v1", api_key: str | None = None, opener=None, sleep=time.sleep) -> None:
        self.model, self.base_url, self._opener, self._sleep = model, base_url.rstrip("/"), opener, sleep
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY", "")

    def complete(self, system: str, user: str, *, temperature: float = 0.0, seed=None, json_mode: bool = True) -> Completion:
        payload = {"model": self.model, "temperature": temperature, "max_tokens": 3000,
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if seed is not None:
            payload["seed"] = int(seed)
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        url = f"{self.base_url}/chat/completions"
        try:
            data = post_json(url, payload, headers, opener=self._opener, sleep=self._sleep)
        except ProviderError as e:
            if "response_format" in str(e) and "response_format" in payload:
                payload.pop("response_format")
                data = post_json(url, payload, headers, opener=self._opener, sleep=self._sleep)
            else:
                raise
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError):
            raise ProviderError(f"unexpected response: {str(data)[:300]}")
        u = data.get("usage", {})
        return Completion(text, u.get("prompt_tokens", 0), u.get("completion_tokens", 0))


class MockProvider:
    """Offline provider for tests and smoke runs. Results produced with it must never be reported as LLM results."""
    name, model = "mock", "mock-1"

    def __init__(self, responder) -> None:
        self._responder = responder

    def complete(self, system: str, user: str, *, temperature: float = 0.0, seed=None, json_mode: bool = True) -> Completion:
        text = self._responder(system, user)
        return Completion(text, len(system + user) // 4, len(text) // 4)


class CachedProvider:
    """Record/replay wrapper: identical requests are answered from disk (reproducible runs, no repeat cost)."""

    def __init__(self, inner, cache_dir: str | Path, mode: str = "readwrite", meter: Meter | None = None,
                 min_interval: float = 0.0, sleep=time.sleep) -> None:
        self.inner, self.dir, self.mode, self.meter = inner, Path(cache_dir), mode, meter or Meter()
        self.min_interval, self._sleep, self._last = min_interval, sleep, 0.0
        self.name, self.model = inner.name, inner.model
        self.dir.mkdir(parents=True, exist_ok=True)

    def complete(self, system: str, user: str, *, temperature: float = 0.0, seed=None, json_mode: bool = True) -> Completion:
        key = hashlib.sha256(json.dumps([self.name, self.model, system, user, temperature, seed, json_mode], sort_keys=True).encode()).hexdigest()
        path = self.dir / f"{key}.json"
        if self.mode != "off" and path.exists():
            self.meter.cache_hits += 1
            d = json.loads(path.read_text(encoding="utf-8"))
            self.meter.prompt_tokens += d["prompt_tokens"]
            self.meter.completion_tokens += d["completion_tokens"]
            return Completion(d["text"], d["prompt_tokens"], d["completion_tokens"])
        if self.mode == "replay":
            raise CacheMiss(f"no cached response for request {key[:12]}")
        if self.meter.max_calls is not None and self.meter.calls >= self.meter.max_calls:
            raise ProviderError("call budget exhausted (--max-calls)")
        if self.min_interval and self._last:
            wait = self.min_interval - (time.time() - self._last)
            if wait > 0:
                self._sleep(wait)
        t0 = time.time()
        c = self.inner.complete(system, user, temperature=temperature, seed=seed, json_mode=json_mode)
        self._last = time.time()
        self.meter.seconds += time.time() - t0
        self.meter.calls += 1
        self.meter.prompt_tokens += c.prompt_tokens
        self.meter.completion_tokens += c.completion_tokens
        if self.mode != "off":
            path.write_text(json.dumps({"text": c.text, "prompt_tokens": c.prompt_tokens, "completion_tokens": c.completion_tokens}), encoding="utf-8")
        return c
