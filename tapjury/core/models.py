"""Per-run model configuration, connection probing and LLM client factory.

This module is the backend for the model settings UI (TJBridge) and the
server's per-run user configuration (TJLead). It is deliberately independent
of environment variables whenever the caller supplies an explicit
:class:`ModelConfig`:

- ``ModelConfig`` describes one provider + model + credential set. Credentials
  come only from explicit caller/runtime configuration; ``repr``/``str`` never
  contain the secret.
- ``test_connection(kind, config)`` performs one minimal real request (no
  retries, <= 10s timeout) and classifies the outcome as one of
  ``connected|missing_config|auth_failed|insufficient_balance|rate_limited|
  timeout|incompatible|error``. Messages are sanitized and never include the
  credential or an unsanitized upstream exception.
- ``make_llm_client(config)`` builds an explicit-credential ``LLMClient`` and
  never falls back to environment variables. Only ``config is None`` keeps the
  local ``LLMClient.from_env()`` default.
"""
from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field, replace
from typing import Any, Mapping
from urllib.parse import urlsplit

import tapjury.core.llm as _llm_module
from tapjury.core.llm import DEFAULT_TIMEOUT, LLMClient
from tapjury.shared.redact import redact_text

PROVIDER_DEEPSEEK = "deepseek"
PROVIDER_JEV = "jev"
SUPPORTED_PROVIDERS = (PROVIDER_DEEPSEEK, PROVIDER_JEV)

DEFAULT_DEEPSEEK_BASE_URL = "https://api.deepseek.com/anthropic"
# Aligned with TJWeb's verified Jev endpoint/model in a later contract update;
# the endpoint is always injectable through ModelConfig.endpoint/base_url.
DEFAULT_JEV_ENDPOINT = ""

ANTHROPIC_VERSION = "2023-06-01"
TEST_CONNECTION_TIMEOUT = 10.0
TEST_CONNECTION_MAX_TIMEOUT = 10.0
MAX_ERROR_SNIPPET = 200
MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # V-11: bounded probe response read (2 MiB)

CONNECTION_STATUSES = (
    "connected",
    "missing_config",
    "auth_failed",
    "insufficient_balance",
    "rate_limited",
    "timeout",
    "incompatible",
    "error",
)


def _as_text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if value is None:
        return ""
    return str(value).strip()


def _as_secret_literals(values: Any) -> tuple[str, ...]:
    out: list[str] = []
    for value in values:
        if isinstance(value, str) and value:
            out.append(value)
    return tuple(dict.fromkeys(out))


def _sanitize_text(
    text: Any,
    literals: tuple[str, ...] = (),
    limit: int | None = None,
) -> str:
    out = "" if text is None else str(text)
    for literal in literals:
        if literal:
            out = out.replace(literal, "[redacted-secret]")
    out = redact_text(out, literals)
    if limit is not None and len(out) > limit:
        out = out[: limit - 1] + "…"
    return out


@dataclass(frozen=True, init=False)
class ModelConfig:
    """Explicit model/credential configuration for one provider.

    ``base_url`` is the Anthropic-compatible base URL used by ``deepseek``
    (defaults to ``https://api.deepseek.com/anthropic``). ``endpoint`` is the
    injectable full endpoint URL for ``jev``; for either provider the other URL
    field is accepted as a fallback. ``key`` / ``token`` are accepted as
    constructor aliases for ``api_key``. Credentials are never included in
    ``repr``/``str``.
    """

    provider: str = PROVIDER_DEEPSEEK
    model: str = ""
    api_key: str = field(default="", repr=False)
    base_url: str = ""
    endpoint: str = ""
    timeout: float = DEFAULT_TIMEOUT

    def __init__(
        self,
        provider: str = PROVIDER_DEEPSEEK,
        model: str = "",
        api_key: str = "",
        base_url: str = "",
        endpoint: str = "",
        timeout: float = DEFAULT_TIMEOUT,
        *,
        key: str | None = None,
        token: str | None = None,
    ) -> None:
        if not api_key:
            if key:
                api_key = key
            elif token:
                api_key = token
        provider_norm = _as_text(provider).lower()
        base_norm = _as_text(base_url).rstrip("/")
        endpoint_norm = _as_text(endpoint)
        if (
            provider_norm == PROVIDER_DEEPSEEK
            and not base_norm
            and not endpoint_norm
        ):
            base_norm = DEFAULT_DEEPSEEK_BASE_URL
        object.__setattr__(self, "provider", provider_norm)
        object.__setattr__(self, "model", _as_text(model))
        object.__setattr__(self, "api_key", _as_text(api_key))
        object.__setattr__(self, "base_url", base_norm)
        object.__setattr__(self, "endpoint", endpoint_norm)
        try:
            timeout_value = float(timeout)
        except (TypeError, ValueError):
            timeout_value = DEFAULT_TIMEOUT
        if not timeout_value > 0:
            timeout_value = DEFAULT_TIMEOUT
        object.__setattr__(self, "timeout", timeout_value)

    @classmethod
    def from_dict(
        cls,
        data: Mapping[str, Any],
        *,
        default_provider: str | None = None,
    ) -> "ModelConfig":
        """Build a config from a JSON-like mapping (``key``/``token`` aliases)."""
        if not isinstance(data, Mapping):
            raise TypeError("config 必须是 ModelConfig 或映射")
        provider = data.get("provider")
        if provider in (None, ""):
            provider = data.get("kind")
        if provider in (None, ""):
            provider = default_provider or PROVIDER_DEEPSEEK
        api_key = ""
        for key in ("api_key", "key", "token"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                api_key = value.strip()
                break
        raw_timeout = data.get("timeout", DEFAULT_TIMEOUT)
        if isinstance(raw_timeout, bool) or not isinstance(raw_timeout, (int, float)):
            raw_timeout = DEFAULT_TIMEOUT
        return cls(
            provider=_as_text(provider),
            model=_as_text(data.get("model")),
            api_key=api_key,
            base_url=_as_text(data.get("base_url")),
            endpoint=_as_text(data.get("endpoint")),
            timeout=raw_timeout,
        )

    def _display(self, value: str) -> str:
        return _sanitize_text(value, (self.api_key,) if self.api_key else ())

    def __repr__(self) -> str:
        return (
            f"ModelConfig(provider={self.provider!r}, model={self.model!r}, "
            f"base_url={self._display(self.base_url)!r}, "
            f"endpoint={self._display(self.endpoint)!r}, "
            f"timeout={self.timeout!r}, "
            f"api_key_configured={bool(self.api_key)})"
        )

    __str__ = __repr__


def _coerce_config(
    config: ModelConfig | Mapping[str, Any] | None,
    *,
    default_provider: str | None = None,
) -> ModelConfig:
    if isinstance(config, ModelConfig):
        if default_provider and not config.provider:
            return replace(config, provider=default_provider)
        return config
    if config is None:
        return ModelConfig(provider=default_provider or PROVIDER_DEEPSEEK)
    if isinstance(config, Mapping):
        return ModelConfig.from_dict(config, default_provider=default_provider)
    raise TypeError("config 必须是 ModelConfig 或映射")


def _raw_secret_literals(config: Any) -> tuple[str, ...]:
    values: list[str] = []
    try:
        if isinstance(config, ModelConfig):
            values.append(config.api_key)
        elif isinstance(config, Mapping):
            for key in ("api_key", "key", "token"):
                value = config.get(key)
                if isinstance(value, str) and value.strip():
                    values.append(value.strip())
    except Exception:
        pass
    return _as_secret_literals(values)


def _deepseek_messages_url(cfg: ModelConfig) -> str:
    base = (cfg.base_url or cfg.endpoint or DEFAULT_DEEPSEEK_BASE_URL).strip()
    base = base.rstrip("/")
    if base.endswith("/v1/messages"):
        return base
    return f"{base}/v1/messages"


def _jev_endpoint_url(cfg: ModelConfig) -> str:
    return (cfg.endpoint or cfg.base_url or DEFAULT_JEV_ENDPOINT).strip()


def _missing_fields(provider: str, cfg: ModelConfig) -> list[str]:
    missing: list[str] = []
    if not cfg.model:
        missing.append("model")
    if not cfg.api_key:
        missing.append("api_key")
    if provider == PROVIDER_JEV:
        if not _jev_endpoint_url(cfg):
            missing.append("endpoint")
    return missing


def _valid_http_url(url: str) -> bool:
    if not url or any(ch.isspace() for ch in url):
        return False
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.hostname)


def _open_url(request: urllib.request.Request, timeout: float):
    """Open one probe request with the no-redirect opener from ``llm``."""
    return _llm_module._open_url(request, timeout)


def _probe_request(
    provider: str, cfg: ModelConfig
) -> tuple[str, bytes, dict[str, str]]:
    if provider == PROVIDER_DEEPSEEK:
        url = _deepseek_messages_url(cfg)
        payload: dict[str, Any] = {
            "model": cfg.model,
            "max_tokens": 8,
            "system": "连接测试，请只简短回复。",
            "messages": [{"role": "user", "content": "ping"}],
        }
        headers = {
            "content-type": "application/json",
            "anthropic-version": ANTHROPIC_VERSION,
            "authorization": f"Bearer {cfg.api_key}",
        }
    else:
        url = _jev_endpoint_url(cfg)
        payload = {
            "model": cfg.model,
            "max_tokens": 8,
            "messages": [{"role": "user", "content": "ping"}],
        }
        headers = {
            "content-type": "application/json",
            "authorization": f"Bearer {cfg.api_key}",
        }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return url, data, headers


def _response_compatible(provider: str, body: Any) -> bool:
    if not isinstance(body, dict):
        return False
    if provider == PROVIDER_DEEPSEEK:
        return isinstance(body.get("content"), list)
    # Jev verification result will pin the exact response shape; accept the
    # common Anthropic ``content`` and OpenAI ``choices`` list shapes here.
    return isinstance(body.get("content"), list) or isinstance(
        body.get("choices"), list
    )


def _read_error_body(exc: BaseException) -> str:
    try:
        raw = exc.read(512)  # type: ignore[attr-defined]
    except TypeError:
        try:
            raw = exc.read()  # type: ignore[attr-defined]
        except Exception:
            return ""
    except Exception:
        return ""
    if isinstance(raw, (bytes, bytearray)):
        return bytes(raw[:512]).decode("utf-8", "replace")
    return str(raw or "")[:512]


def _close_quietly(obj: Any) -> None:
    if obj is None:
        return
    try:
        obj.close()
    except Exception:
        pass


def _error_snippet(body: str, literals: tuple[str, ...]) -> str:
    text = (body or "").strip()
    if not text:
        return ""
    try:
        parsed = json.loads(text)
    except (ValueError, TypeError):
        parsed = None
    if isinstance(parsed, dict):
        err = parsed.get("error")
        message: Any = None
        if isinstance(err, dict):
            message = err.get("message") or err.get("code") or err.get("type")
        elif isinstance(err, str):
            message = err
        if not message:
            message = parsed.get("message") or parsed.get("detail")
        if isinstance(message, str) and message.strip():
            text = message.strip()
    return _sanitize_text(text, literals, MAX_ERROR_SNIPPET)


def _classify_http_status(code: int) -> tuple[str, str]:
    if code in (401, 403):
        return "auth_failed", "授权失败，请检查密钥"
    if code == 402:
        return "insufficient_balance", "账户余额不足"
    if code == 429:
        return "rate_limited", "请求过于频繁（限流）"
    if code in (408, 504):
        return "timeout", "请求超时"
    return "error", "连接失败"


def _is_timeout(exc: BaseException) -> bool:
    if isinstance(exc, TimeoutError):
        return True
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", None)
        if isinstance(reason, TimeoutError):
            return True
        text = str(reason if reason is not None else exc).lower()
    else:
        text = str(exc).lower()
    return "timed out" in text or "timeout" in text


def _exception_detail(exc: BaseException, literals: tuple[str, ...]) -> str:
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", None)
        detail = str(reason) if reason is not None else str(exc)
    else:
        detail = str(exc)
    detail = detail.strip() or type(exc).__name__
    return _sanitize_text(detail, literals, MAX_ERROR_SNIPPET)


def _response_status(response: Any) -> int | None:
    status = getattr(response, "status", None)
    if status is None:
        getcode = getattr(response, "getcode", None)
        if callable(getcode):
            try:
                status = getcode()
            except Exception:
                status = None
    if isinstance(status, bool) or not isinstance(status, int):
        return None
    return status


def _read_response_body(response: Any, limit: int) -> tuple[bytes, bool]:
    """Read at most ``limit + 1`` bytes; return (body, too_large)."""
    try:
        raw = response.read(limit + 1)
    except TypeError:
        # Test doubles may implement read() without a size argument.
        raw = response.read()
    if raw is None:
        return b"", False
    if isinstance(raw, str):
        data = raw.encode("utf-8", "replace")
    elif isinstance(raw, (bytes, bytearray)):
        data = bytes(raw)
    else:
        data = str(raw).encode("utf-8", "replace")
    if len(data) > limit:
        return b"", True
    return data, False


def test_connection(
    kind: str,
    config: ModelConfig | Mapping[str, Any] | None,
    *,
    timeout: float | None = None,
    opener: Any = None,
) -> dict[str, Any]:
    """Probe one provider with a minimal real request and classify the result.

    Returns exactly ``{"ok", "status", "message", "http_status", "latency_ms"}``.
    ``kind`` must match ``ModelConfig.provider`` (``deepseek`` or ``jev``).
    The probe issues at most one request, uses a timeout capped at 10 seconds,
    never follows redirects and never logs or returns the credential.
    """
    started_at = time.monotonic()

    def elapsed_ms() -> int:
        return max(0, int(round((time.monotonic() - started_at) * 1000)))

    raw_literals = _raw_secret_literals(config)

    def result(
        status: str,
        message: str,
        http_status: int | None = None,
        *,
        literals: tuple[str, ...] = raw_literals,
        measure: bool = True,
    ) -> dict[str, Any]:
        return {
            "ok": status == "connected",
            "status": status,
            "message": _sanitize_text(message, literals, 500),
            "http_status": http_status,
            "latency_ms": elapsed_ms() if measure else 0,
        }

    if not isinstance(kind, str) or not kind.strip():
        return result("error", "缺少连接类型 kind", measure=False)
    kind_norm = kind.strip().lower()
    if kind_norm not in SUPPORTED_PROVIDERS:
        return result("error", f"不支持的连接类型：{kind_norm}", measure=False)

    try:
        cfg = _coerce_config(config, default_provider=kind_norm)
    except Exception:
        return result("error", "模型配置格式无效", measure=False)

    literals = _as_secret_literals((*raw_literals, cfg.api_key))
    if cfg.provider and cfg.provider.lower() != kind_norm:
        return result(
            "error",
            f"连接类型与配置提供方不一致：kind={kind_norm} provider={cfg.provider}",
            literals=literals,
            measure=False,
        )

    missing = _missing_fields(kind_norm, cfg)
    if missing:
        return result(
            "missing_config",
            "缺少模型配置：" + "、".join(missing),
            literals=literals,
            measure=False,
        )

    url, data, headers = _probe_request(kind_norm, cfg)
    if not _valid_http_url(url):
        return result(
            "error", "endpoint 必须是有效的 http(s) URL", literals=literals, measure=False
        )

    if timeout is None:
        try:
            probe_timeout = float(cfg.timeout)
        except (TypeError, ValueError):
            probe_timeout = TEST_CONNECTION_TIMEOUT
    else:
        try:
            probe_timeout = float(timeout)
        except (TypeError, ValueError):
            probe_timeout = TEST_CONNECTION_TIMEOUT
    if not probe_timeout > 0:
        probe_timeout = TEST_CONNECTION_TIMEOUT
    probe_timeout = min(probe_timeout, TEST_CONNECTION_MAX_TIMEOUT)

    if kind_norm == PROVIDER_JEV:
        # V-05: TypeSafe System One probe lives in tapjury.web.jev (T-033).
        # Lazy import keeps core usable if the web adapter is unavailable or
        # older; missing probe_connection falls back to the generic probe.
        try:
            from tapjury.web.jev import probe_connection as web_probe_connection
        except (ImportError, AttributeError):
            web_probe_connection = None
        except Exception:
            web_probe_connection = None
        if callable(web_probe_connection):
            try:
                web_result = web_probe_connection(
                    cfg.api_key,
                    model=cfg.model,
                    endpoint=url,
                    timeout=probe_timeout,
                )
            except Exception as exc:
                status_name = str(getattr(exc, "status", "") or "error").strip().lower()
                if status_name not in CONNECTION_STATUSES:
                    status_name = "error"
                http_code = getattr(exc, "http_status", None)
                if isinstance(http_code, bool) or not isinstance(http_code, int):
                    http_code = None
                return result(
                    status_name,
                    _exception_detail(exc, literals),
                    http_code,
                    literals=literals,
                )
            if isinstance(web_result, Mapping):
                status_name = str(web_result.get("status") or "error").strip().lower()
                if status_name not in CONNECTION_STATUSES:
                    status_name = "error"
                message_value = web_result.get("message")
                if not isinstance(message_value, str) or not message_value.strip():
                    message_value = "连接成功" if status_name == "connected" else "连接失败"
                http_code = web_result.get("http_status")
                if isinstance(http_code, bool) or not isinstance(http_code, int):
                    http_code = None
                latency_value = web_result.get("latency_ms")
                if (
                    isinstance(latency_value, bool)
                    or not isinstance(latency_value, int)
                    or latency_value < 0
                ):
                    latency_value = elapsed_ms()
                return {
                    "ok": status_name == "connected",
                    "status": status_name,
                    "message": _sanitize_text(message_value, literals, 500),
                    "http_status": http_code,
                    "latency_ms": int(latency_value),
                }
            return result(
                "error", "Jev 探测返回无效结果", None, literals=literals
            )

    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    response: Any = None
    raw: bytes = b""
    response_too_large = False
    status_code: int | None = None
    try:
        if opener is not None:
            response = opener.open(request, timeout=probe_timeout)
        else:
            response = _open_url(request, timeout=probe_timeout)
        status_code = _response_status(response)
        raw, response_too_large = _read_response_body(response, MAX_RESPONSE_BYTES)
    except urllib.error.HTTPError as exc:
        code = int(getattr(exc, "code", 0) or 0)
        body_text = _read_error_body(exc)
        _close_quietly(exc)
        status_code = code if code else None
        if 200 <= code < 300:
            # Unusual HTTPError wrapper for a 2xx; treat as malformed.
            return result(
                "incompatible", "响应格式不符合预期", status_code, literals=literals
            )
        status_name, headline = _classify_http_status(code)
        snippet = _error_snippet(body_text, literals)
        message = f"{headline}（HTTP {code}）"
        if snippet:
            message += f"：{snippet}"
        return result(status_name, message, status_code, literals=literals)
    except (
        urllib.error.URLError,
        TimeoutError,
        OSError,
        http.client.HTTPException,
    ) as exc:
        if _is_timeout(exc):
            return result("timeout", "连接超时", None, literals=literals)
        detail = _exception_detail(exc, literals)
        return result(
            "error", f"连接失败：{detail}", None, literals=literals
        )
    except Exception as exc:
        detail = _exception_detail(exc, literals)
        return result("error", f"连接失败：{detail}", None, literals=literals)
    finally:
        _close_quietly(response)

    if response_too_large:
        if status_code is not None and not (200 <= status_code < 300):
            status_name, headline = _classify_http_status(status_code)
            return result(
                status_name,
                f"{headline}（HTTP {status_code}）",
                status_code,
                literals=literals,
            )
        return result(
            "incompatible",
            f"响应过大（超过 {MAX_RESPONSE_BYTES} 字节上限）",
            status_code,
            literals=literals,
        )

    if status_code is not None and not (200 <= status_code < 300):
        status_name, headline = _classify_http_status(status_code)
        snippet = _error_snippet(
            raw[:512].decode("utf-8", "replace"), literals
        )
        message = f"{headline}（HTTP {status_code}）"
        if snippet:
            message += f"：{snippet}"
        return result(status_name, message, status_code, literals=literals)

    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, TypeError):
        return result(
            "incompatible",
            "响应格式不符合预期（非 JSON 响应）",
            status_code,
            literals=literals,
        )
    if not _response_compatible(kind_norm, body):
        return result(
            "incompatible",
            "响应格式不符合预期",
            status_code,
            literals=literals,
        )
    return result("connected", "连接成功", status_code, literals=literals)


# Keep pytest from collecting this public API function when a test module
# imports it directly (``from tapjury.core.models import test_connection``).
test_connection.__test__ = False  # type: ignore[attr-defined]


def make_llm_client(
    config: ModelConfig | Mapping[str, Any] | None = None,
) -> LLMClient:
    """Build an explicit-credential ``LLMClient`` from ``config``.

    When ``config`` is not ``None`` the client uses only the supplied fields
    and never reads ``TAPJURY_LLM_*`` / ``ANTHROPIC_*`` environment variables,
    even if fields are missing (the resulting client is simply unavailable).
    Only ``config is None`` keeps the existing ``LLMClient.from_env()`` default.
    """
    if config is None:
        return LLMClient.from_env()

    cfg = _coerce_config(config, default_provider=PROVIDER_DEEPSEEK)
    provider = cfg.provider or PROVIDER_DEEPSEEK
    if provider not in SUPPORTED_PROVIDERS:
        raise ValueError(f"不支持的模型提供方：{provider!r}")

    if provider == PROVIDER_DEEPSEEK:
        base_url = cfg.base_url or cfg.endpoint or DEFAULT_DEEPSEEK_BASE_URL
    else:
        base_url = cfg.base_url or cfg.endpoint or DEFAULT_JEV_ENDPOINT
    return LLMClient(
        base_url=base_url,
        token=cfg.api_key,
        model=cfg.model,
        timeout=cfg.timeout,
    )
