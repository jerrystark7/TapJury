"""Anthropic Messages-compatible LLM client for TapJury core.

Implements docs/contracts.md section 6:

- Environment precedence:
    TAPJURY_LLM_BASE_URL -> ANTHROPIC_BASE_URL
    TAPJURY_LLM_TOKEN    -> ANTHROPIC_AUTH_TOKEN -> ANTHROPIC_API_KEY
    TAPJURY_LLM_MODEL    -> ANTHROPIC_MODEL
    TAPJURY_LLM_TIMEOUT  (seconds, default 60)
- POST {base_url}/v1/messages with the Anthropic text protocol.
- Only ``type == "text"`` content blocks are concatenated; thinking blocks are
  ignored.
- Network/HTTP errors are retried at most twice (429 / 5xx / connection
  errors, including ``http.client.HTTPException`` such as ``IncompleteRead``,
  ``RemoteDisconnected`` and ``BadStatusLine``). Still failing raises
  ``LLMError``.
- The API token is never written to logs, traces, reports, exception text, or
  repr(). Error strings are redacted before they leave this module.
- HTTP redirects (3xx) are never followed and ``Authorization`` is never
  forwarded to a redirect target; the request fails with a sanitized
  ``LLMError`` without retrying.
"""
from __future__ import annotations

import http.client
import json
import os
import time
import urllib.error
import urllib.request
from typing import Any

from tapjury.shared.redact import redact_text

DEFAULT_TIMEOUT = 60.0
MAX_RETRIES = 2  # retries after the initial attempt (at most 3 requests)
MAX_RESPONSE_BYTES = 8 * 1024 * 1024  # V-11: bounded response read (8 MiB)


class LLMError(RuntimeError):
    """Model client failure. The message is always safe to log (token-free)."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse every 3xx response; never follow it or forward Authorization."""

    def _refuse(self, req, fp, code, msg, headers):
        try:
            fp.close()
        except Exception:
            pass
        raise urllib.error.HTTPError(
            req.full_url,
            code,
            "redirect refused",
            headers,
            None,
        )

    http_error_301 = _refuse
    http_error_302 = _refuse
    http_error_303 = _refuse
    http_error_307 = _refuse
    http_error_308 = _refuse


def _open_url(request: urllib.request.Request, timeout: float):
    """Open one request with an opener that never follows redirects."""
    opener = urllib.request.build_opener(_NoRedirectHandler())
    return opener.open(request, timeout=timeout)


def _read_response_limited(response: Any, limit: int) -> tuple[bytes | None, bool]:
    """Read at most ``limit + 1`` bytes; return (body, too_large)."""
    try:
        raw = response.read(limit + 1)
    except TypeError:
        # Test doubles may implement read() without a size argument.
        raw = response.read()
    if raw is None:
        return None, False
    if isinstance(raw, str):
        data = raw.encode("utf-8", "replace")
    elif isinstance(raw, (bytes, bytearray)):
        data = bytes(raw)
    else:
        data = str(raw).encode("utf-8", "replace")
    if len(data) > limit:
        return None, True
    return data, False


def _first_env(*names: str) -> str:
    for name in names:
        value = os.environ.get(name)
        if value is not None and value.strip():
            return value.strip()
    return ""


def _timeout_from_env() -> float:
    raw = os.environ.get("TAPJURY_LLM_TIMEOUT", "")
    if raw and raw.strip():
        try:
            value = float(raw.strip())
        except ValueError:
            value = 0.0
        if value > 0:
            return value
    return DEFAULT_TIMEOUT


class LLMClient:
    """Small stdlib-only client for an Anthropic Messages-compatible endpoint."""

    def __init__(
        self,
        *,
        base_url: str = "",
        token: str = "",
        model: str = "",
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = MAX_RETRIES,
        backoff_seconds: float = 0.5,
    ) -> None:
        self.base_url = base_url.strip().rstrip("/") if isinstance(base_url, str) else ""
        self.token = token.strip() if isinstance(token, str) else ""
        self.model = model.strip() if isinstance(model, str) else ""
        try:
            timeout_value = float(timeout)
        except (TypeError, ValueError):
            timeout_value = DEFAULT_TIMEOUT
        self.timeout = timeout_value if timeout_value > 0 else DEFAULT_TIMEOUT
        try:
            retries = int(max_retries)
        except (TypeError, ValueError):
            retries = MAX_RETRIES
        self.max_retries = max(0, min(retries, MAX_RETRIES))
        try:
            self.backoff_seconds = max(0.0, float(backoff_seconds))
        except (TypeError, ValueError):
            self.backoff_seconds = 0.0

    @classmethod
    def from_env(cls) -> "LLMClient":
        return cls(
            base_url=_first_env("TAPJURY_LLM_BASE_URL", "ANTHROPIC_BASE_URL"),
            token=_first_env("TAPJURY_LLM_TOKEN", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY"),
            model=_first_env("TAPJURY_LLM_MODEL", "ANTHROPIC_MODEL"),
            timeout=_timeout_from_env(),
        )

    # -- configuration state -------------------------------------------------
    def missing_config(self) -> list[str]:
        missing: list[str] = []
        if not self.base_url:
            missing.append("TAPJURY_LLM_BASE_URL/ANTHROPIC_BASE_URL")
        if not self.token:
            missing.append("TAPJURY_LLM_TOKEN/ANTHROPIC_AUTH_TOKEN/ANTHROPIC_API_KEY")
        if not self.model:
            missing.append("TAPJURY_LLM_MODEL/ANTHROPIC_MODEL")
        return missing

    @property
    def available(self) -> bool:
        return not self.missing_config()

    def unavailable_reason(self) -> str:
        missing = self.missing_config()
        if not missing:
            return ""
        return "模型不可用：未配置 " + "、".join(missing)

    def secret_literals(self) -> tuple[str, ...]:
        """Literal secrets this client knows about (for redaction); never log."""
        return (self.token,) if self.token else ()

    def __repr__(self) -> str:
        return (
            f"LLMClient(base_url={self._sanitize(self.base_url)!r}, "
            f"model={self.model!r}, timeout={self.timeout!r}, "
            f"token_configured={bool(self.token)})"
        )

    __str__ = __repr__

    # -- redaction / request -------------------------------------------------
    def _sanitize(self, text: str) -> str:
        out = "" if text is None else str(text)
        if self.token:
            out = out.replace(self.token, "[redacted-secret]")
        return redact_text(out, self.secret_literals())

    def _sleep(self, attempt_index: int) -> None:
        if self.backoff_seconds > 0:
            time.sleep(self.backoff_seconds * (attempt_index + 1))

    def complete(
        self,
        system: str,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int = 1024,
    ) -> str:
        """Send one Messages request and return the concatenated text blocks."""
        if not self.available:
            raise LLMError(self.unavailable_reason())

        url = f"{self.base_url}/v1/messages"
        payload = {
            "model": self.model,
            "max_tokens": int(max_tokens),
            "system": system,
            "messages": messages,
        }
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "content-type": "application/json",
            "anthropic-version": "2023-06-01",
            "authorization": f"Bearer {self.token}",
        }
        attempts = self.max_retries + 1
        last_error = "unknown error"

        for attempt in range(attempts):
            response = None
            raw: bytes | None = None
            response_too_large = False
            retry_after_error = False
            fatal_error: str | None = None
            try:
                request = urllib.request.Request(url, data=data, headers=headers, method="POST")
                response = _open_url(request, timeout=self.timeout)
                raw, response_too_large = _read_response_limited(
                    response, MAX_RESPONSE_BYTES
                )
            except urllib.error.HTTPError as exc:
                status = int(getattr(exc, "code", 0) or 0)
                try:
                    body = exc.read(512).decode("utf-8", "replace")
                except Exception:
                    body = ""
                finally:
                    try:
                        exc.close()
                    except Exception:
                        pass
                if 300 <= status <= 399:
                    # Redirects are never followed; the request is not retried
                    # and no headers (especially Authorization) go elsewhere.
                    last_error = f"HTTP {status} redirect refused"
                    fatal_error = self._sanitize(f"model request failed ({last_error})")
                else:
                    snippet = self._sanitize(body.strip())[:300]
                    last_error = f"HTTP {status}" + (f": {snippet}" if snippet else "")
                    if (status == 429 or 500 <= status <= 599) and attempt < attempts - 1:
                        retry_after_error = True
                    else:
                        fatal_error = self._sanitize(f"model request failed ({last_error})")
            except (
                urllib.error.URLError,
                TimeoutError,
                OSError,
                http.client.HTTPException,
            ) as exc:
                reason = getattr(exc, "reason", exc)
                detail = str(reason) or type(reason).__name__
                last_error = (
                    f"connection error ({type(exc).__name__}): {self._sanitize(detail)}"
                )
                if attempt < attempts - 1:
                    retry_after_error = True
                else:
                    fatal_error = self._sanitize(
                        f"model request failed after {attempts} attempt(s): {last_error}"
                    )
            except Exception as exc:
                detail = self._sanitize(str(exc) or type(exc).__name__)
                fatal_error = self._sanitize(
                    f"model request failed: {type(exc).__name__}: {detail}"
                )
            finally:
                if response is not None:
                    try:
                        response.close()
                    except Exception:
                        pass

            # Raise outside the except handler so neither __cause__ nor
            # __context__ can carry an unsanitized upstream exception (which
            # might contain the API token in its text/arguments).
            if retry_after_error:
                self._sleep(attempt)
                continue
            if fatal_error is not None:
                raise LLMError(fatal_error)
            if response_too_large:
                raise LLMError(
                    self._sanitize(
                        f"model response too large: exceeded {MAX_RESPONSE_BYTES} bytes"
                    )
                )
            if raw is None:
                raise LLMError(self._sanitize("model request failed: empty response"))

            parse_error: str | None = None
            body_obj: Any = None
            try:
                decoded = raw.decode("utf-8")
                body_obj = json.loads(decoded)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                parse_error = self._sanitize(
                    f"invalid JSON response from model service: {exc}"
                )
            if parse_error is not None:
                raise LLMError(parse_error)

            content = body_obj.get("content") if isinstance(body_obj, dict) else None
            if not isinstance(content, list):
                raise LLMError("invalid response from model service: missing content list")

            parts: list[str] = []
            for block in content:
                if isinstance(block, dict) and block.get("type") == "text":
                    text = block.get("text")
                    if isinstance(text, str):
                        parts.append(text)
            return "".join(parts)

        raise LLMError(self._sanitize(f"model request failed: {last_error}"))
