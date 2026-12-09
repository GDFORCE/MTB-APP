"""Model client for the condition inventory: OpenAI Responses API, shared cached prefix, raw usage kept.

Caching options (``prompt_cache_options``: mode, ttl, prewarm; ``prompt_cache_breakpoint`` on content parts)
are sent as plain request fields, so they work with SDK versions that do not type them. Explicit mode puts a
breakpoint after each shared block (the protocol; for reviews also the list of all conditions), so the varying
task after it is billed as ordinary input, not as a cache write. If the provider rejects explicit breakpoints the
client falls back to implicit caching, then to no options, and records each step in ``notes``.

Service tier (``PROTOCOL_V3_SERVICE_TIER``, default "flex"): Flex runs the same model on the same request at half
the Standard price, only slower. If the provider rejects Flex the client switches to Standard for the rest of the
run; if Flex stays unavailable for one call after the retries, that call alone is sent at Standard. Both are
recorded in ``notes``, and each reply carries the tier it was billed at (``serviceTier``).
"""

from __future__ import annotations

import os
import time
from typing import Any, Callable, Protocol

from .usage import service_tier as configured_tier

WAITS = (10, 30, 60, 120)


class CallError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class CacheOptionsRejected(RuntimeError):
    """The provider rejected the prompt-cache options of a request (nothing was billed)."""


class ServiceTierRejected(RuntimeError):
    """The provider rejected the requested service tier (nothing was billed)."""


class Reply(dict):
    """{"text", "status" (complete|cut_short|failed), "usage" (raw provider usage), "id", "latency"}."""


class ModelClient(Protocol):
    model: str
    reasoning_effort: str | None
    cache_ttl: str

    def call(self, messages: list[dict[str, Any]], breakpoints: tuple[int, ...] = ()) -> Reply: ...

    def prewarm(self, prefix: list[dict[str, Any]], breakpoints: tuple[int, ...] = ()) -> Reply | None: ...


def _billed_tier(data: dict[str, Any]) -> str:
    """The tier the provider says it billed ("flex" or "default"); the tier sent when it does not say."""
    reported = data.get("service_tier")
    if isinstance(reported, str) and reported:
        return reported
    return "flex" if data.get("_tier") == "flex" else "default"


def _output_text(data: dict[str, Any]) -> str:
    parts = []
    for item in data.get("output") or []:
        if item.get("type") == "message":
            for content in item.get("content") or []:
                if content.get("type") == "output_text":
                    parts.append(content.get("text") or "")
    return "".join(parts)


class ResponsesClient:
    def __init__(self, *, model: str | None = None, reasoning_effort: str | None = "medium", cache_ttl: str = "12h",
                 cache_mode: str = "explicit", max_output_tokens: int = 100_000, timeout: float = 1800,
                 api_key: str | None = None, on_status: Callable[[str], None] | None = None,
                 service_tier: str | None = None):
        self.model = model or os.getenv("PROTOCOL_V3_MODEL") or os.getenv("KIT_EXTRACTION_MODEL") or "gpt-6-sol"
        self.reasoning_effort = reasoning_effort
        self.cache_ttl = cache_ttl
        self.service_tier = "flex" if (service_tier or configured_tier()) == "flex" else "standard"
        self.max_output_tokens = max_output_tokens
        self.timeout = timeout
        self.api_key = api_key or os.getenv("OPENAI_API_KEY") or ""
        self.cache_mode = cache_mode  # "explicit" (breakpoints after the shared blocks) or "implicit"
        self.cache_options = True
        self.notes: list[str] = []
        self.on_status = on_status or (lambda message: None)
        self._client = None

    def _openai(self):
        if self._client is None:
            if not self.api_key:
                raise CallError("no_api_key", "OPENAI_API_KEY is not set.")
            import openai

            self._client = openai.OpenAI(api_key=self.api_key, max_retries=0, timeout=self.timeout)
        return self._client

    def _create(self, body: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
        import openai

        last: Exception | None = None
        for attempt in range(len(WAITS) + 1):
            try:
                raw = self._openai().responses.with_raw_response.create(**body, extra_body=extra or None)
                return raw.http_response.json()
            except openai.BadRequestError as error:
                text = str(error).lower()
                if body.get("service_tier") and ("service_tier" in text or "flex" in text):
                    raise ServiceTierRejected(str(error)) from error
                if extra.get("prompt_cache_options") and "prompt_cache" in text:
                    raise CacheOptionsRejected(str(error)) from error
                too_large = "context" in text and ("length" in text or "window" in text) or "too many input tokens" in text
                raise CallError("prompt_too_large" if too_large else "bad_request", str(error)) from error
            except openai.AuthenticationError as error:
                raise CallError("auth", "The model key was rejected.") from error
            except openai.RateLimitError as error:
                lowered = str(error).lower()
                if "insufficient_quota" in lowered or "credits" in lowered:
                    raise CallError("no_credits", f"The model account has no credits or quota left: {error}") from error
                last = error
            except (openai.InternalServerError, openai.APIConnectionError, openai.APITimeoutError) as error:
                last = error
            if attempt < len(WAITS):
                self.on_status(f"model busy or unreachable, retrying in {WAITS[attempt]}s")
                time.sleep(WAITS[attempt])
        raise CallError("unavailable", f"The model stayed unavailable: {last}")

    def body(self, messages: list[dict[str, Any]], breakpoints: tuple[int, ...] = (), *,
             prewarm: bool = False, tier: str | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
        """(request body, extra body). In explicit mode each message listed in ``breakpoints`` becomes an
        ``input_text`` part carrying ``prompt_cache_breakpoint``; everything after the last breakpoint is billed
        as uncached input with no cache-write charge (provider guide, read 2026-11-27). ``tier`` overrides the
        client's service tier for this one request."""
        explicit = self.cache_options and self.cache_mode == "explicit" and bool(breakpoints)
        rendered = []
        for i, message in enumerate(messages):
            if explicit and i in breakpoints:
                rendered.append({"role": message["role"], "content": [{
                    "type": "input_text", "text": message["content"],
                    "prompt_cache_breakpoint": {"mode": "explicit", "ttl": self.cache_ttl}}]})
            else:
                rendered.append(message)
        body: dict[str, Any] = {
            "model": self.model, "input": rendered, "store": False,
            "text": {"format": {"type": "json_object"}}, "max_output_tokens": self.max_output_tokens,
        }
        if self.reasoning_effort:
            body["reasoning"] = {"effort": self.reasoning_effort}
        if (tier or self.service_tier) == "flex":
            body["service_tier"] = "flex"
        options: dict[str, Any] = {}
        if self.cache_options:
            options["ttl"] = self.cache_ttl
            if explicit:
                options["mode"] = "explicit"
            if prewarm:
                options["prewarm"] = True
        return body, ({"prompt_cache_options": options} if options else {})

    def _send(self, messages: list[dict[str, Any]], breakpoints: tuple[int, ...], *, prewarm: bool) -> dict[str, Any]:
        """Send; when the provider rejects the cache options, step down explicit -> implicit -> none and say so.
        Flex rejected -> Standard from now on; Flex still unavailable after the retries -> this request alone at
        Standard. The returned data carries ``_tier``, the tier the request was sent at."""
        tier = self.service_tier
        while True:
            body, extra = self.body(messages, breakpoints, prewarm=prewarm, tier=tier)
            try:
                data = self._create(body, extra)
                data["_tier"] = tier
                return data
            except ServiceTierRejected as error:
                tier = "standard"
                if not prewarm:
                    self.service_tier = "standard"
                self.notes.append(f"The provider rejected Flex ({error}); "
                                  + ("the prewarm was sent at Standard." if prewarm else "Standard is used from now on."))
            except CallError as error:
                if error.code != "unavailable" or tier != "flex":
                    raise
                tier = "standard"
                self.notes.append(f"Flex stayed unavailable after retries ({error}); this request was sent at Standard.")
                self.on_status("Flex unavailable, sending this request at Standard")
            except CacheOptionsRejected as error:
                if prewarm:
                    raise CallError("bad_request", str(error)) from error  # never resend a prewarm as a paid call
                if self.cache_mode == "explicit":
                    self.cache_mode = "implicit"
                    self.notes.append(f"The provider rejected explicit cache breakpoints ({error}); implicit caching is used.")
                else:
                    self.cache_options = False
                    self.notes.append(f"The provider rejected prompt_cache_options ({error}); no cache options are sent.")

    def call(self, messages: list[dict[str, Any]], breakpoints: tuple[int, ...] = ()) -> Reply:
        started = time.monotonic()
        data = self._send(messages, breakpoints, prewarm=False)
        status = data.get("status")
        reason = (data.get("incomplete_details") or {}).get("reason")
        state = "complete" if status == "completed" else ("cut_short" if reason == "max_output_tokens" else "failed")
        return Reply(text=_output_text(data), status=state, usage=data.get("usage") or {}, id=data.get("id"),
                     latency=round(time.monotonic() - started, 2), providerStatus=status, reason=reason,
                     cacheMode=self.cache_mode if self.cache_options else "none", serviceTier=_billed_tier(data))

    def prewarm(self, prefix: list[dict[str, Any]], breakpoints: tuple[int, ...] = ()) -> Reply | None:
        """Write the shared prefix to the cache without generating output. None when not supported."""
        if not self.cache_options:
            return None
        started = time.monotonic()
        try:
            data = self._send(prefix, breakpoints, prewarm=True)
        except CallError as error:
            if error.code == "bad_request":
                self.notes.append(f"Prewarm is not available ({error}); the first section call writes the cache.")
                return None
            raise
        return Reply(text=_output_text(data), status="complete", usage=data.get("usage") or {}, id=data.get("id"),
                     latency=round(time.monotonic() - started, 2), providerStatus=data.get("status"), reason=None,
                     cacheMode=self.cache_mode, serviceTier=_billed_tier(data))
