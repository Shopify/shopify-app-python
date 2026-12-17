"""HTTP log redaction utilities."""

from __future__ import annotations

import json
import re
from typing import Dict, Set, cast

from ..types import RequestInput

_REDACTED = "[REDACTED]"
_SENSITIVE_BODY_FIELDS = {
    "client_secret",
    "subject_token",
    "refresh_token",
    "access_token",
    # A client assertion authenticates the app, so a log sink must not keep it.
    "client_assertion",
}
# Fields an OAuth token endpoint returns that are reusable credentials. A debug
# log is a lower-trust sink than the app runtime, so these must never reach it.
_SENSITIVE_RESPONSE_BODY_FIELDS = {
    "access_token",
    "refresh_token",
    "client_secret",
}
_SENSITIVE_HEADER_FIELDS = {
    "x-shopify-access-token",
    "authorization",
    "proxy-authorization",
    "cookie",
    "set-cookie",
    "x-shopify-hmac-sha256",
    "shopify-hmac-sha256",
    "shopify-storefront-private-token",
    "x-shopify-storefront-access-token",
}
_URL_HEADER_FIELDS = {"referer", "location"}
_SENSITIVE_URL_PARAMS = {"signature", "id_token", "hmac"}


def _encoded_name(name: str) -> str:
    """Build a pattern for a param name with any of its characters percent-encoded."""
    return "".join(
        f"(?:{re.escape(c)}|%{ord(c):02x}|%{ord(c.upper()):02x})" for c in name
    )


def _redact_params(text: str, names: Set[str], start: str) -> str:
    """Redact the values of the named params in a query or form-encoded string."""
    for name in names:
        text = re.sub(
            "(" + start + _encoded_name(name) + "=)[^&]*",
            r"\g<1>" + _REDACTED,
            text,
            flags=re.IGNORECASE,
        )
    return text


def _redact_json_fields(
    parsed: object, fields: Set[str] = _SENSITIVE_BODY_FIELDS
) -> bool:
    """Redact sensitive fields at any depth of a parsed JSON body, in place.

    Returns True when at least one field value was replaced.
    """
    modified = False
    pending = [parsed]
    while pending:
        node = pending.pop()
        if isinstance(node, dict):
            for key, value in node.items():
                if key in fields:
                    node[key] = _REDACTED
                    modified = True
                else:
                    pending.append(value)
        elif isinstance(node, list):
            pending.extend(node)
    return modified


def _unparsed_json_may_name(body: str, names: Set[str]) -> bool:
    """Whether a body that did not parse starts like JSON and may name a field.

    A JSON string can write any character as an escape, so a backslash counts
    as a name.
    """
    if body.lstrip("\ufeff \t\r\n")[:1] not in ("{", "["):
        return False
    return "\\" in body or any(name in body for name in names)


def _redact_text_body(body: str) -> str:
    """Redact a body that did not parse as JSON.

    JSON that is cut short or too deeply nested to parse can't be redacted
    field by field, so none of it is logged when it may name a sensitive
    field. Any other body is redacted as form-encoded, and so is any
    `"name":"value"` in it.
    """
    if _unparsed_json_may_name(body, _SENSITIVE_BODY_FIELDS):
        return _REDACTED

    names = "|".join(re.escape(name) for name in _SENSITIVE_BODY_FIELDS)
    body = re.sub(
        r'("(?:' + names + r')"\s*:\s*)"(?:[^"\\]|\\.)*"?',
        r'\g<1>"' + _REDACTED + '"',
        body,
        flags=re.DOTALL,
    )
    return _redact_params(body, _SENSITIVE_BODY_FIELDS, "(?:^|&)")


def _header_name(key: object) -> str:
    """Return a header name in lower case, or "" when it is not text."""
    if isinstance(key, (bytes, bytearray)):
        return key.decode("latin-1").lower()
    return key.lower() if isinstance(key, str) else ""


def _redact_url_header(value: object) -> object:
    """Redact sensitive query parameters in one value of a URL-carrying header.

    A value that is not str or bytes is returned unchanged.
    """
    if isinstance(value, str):
        return _sanitize_url(value)
    if isinstance(value, bytes):
        return _sanitize_url(value.decode("latin-1")).encode("latin-1")
    return value


def _redact_header(key: object, value: object) -> object:
    name = _header_name(key)
    if name in _SENSITIVE_HEADER_FIELDS:
        return _REDACTED
    # Embedded app URLs and redirects can carry sensitive query parameters.
    # Frameworks give a header value as one value or as a list of them.
    if name in _URL_HEADER_FIELDS:
        if isinstance(value, list):
            return [_redact_url_header(item) for item in value]
        return _redact_url_header(value)
    return value


def redact_http_response_headers(headers: Dict[str, str]) -> Dict[str, str]:
    """Redact sensitive headers and URL-carrying headers before logging them."""
    if not callable(getattr(headers, "items", None)):
        return headers
    return {k: cast(str, _redact_header(k, v)) for k, v in headers.items()}


def _sanitize_url(url: str) -> str:
    """Redact sensitive query parameter values in a URL string."""
    return _redact_params(url, _SENSITIVE_URL_PARAMS, "[?&]")


def redact_http_log(req: RequestInput) -> RequestInput:
    """Redact sensitive values from a req object before including it in HTTP logs.

    Redacts:
    - Request body fields: client_secret, subject_token, refresh_token,
      access_token, client_assertion
    - Request headers: Authorization, Proxy-Authorization, Cookie, Set-Cookie,
      X-Shopify-Access-Token, X-Shopify-Hmac-SHA256, Shopify-Hmac-SHA256,
      Shopify-Storefront-Private-Token, X-Shopify-Storefront-Access-Token
      (case-insensitive), plus sensitive query params in Referer and Location
    - Request URL params: signature, id_token, hmac (case-insensitive)
    """
    # Work with a plain dict so we can preserve non-conforming runtime values
    # (TypedDict is not enforced at runtime; callers may pass invalid field types)
    result: dict = dict(req)

    # Frameworks pass headers as mappings that are not dicts, so read any items()
    if callable(getattr(result.get("headers"), "items", None)):
        result["headers"] = {
            k: _redact_header(k, v) for k, v in result["headers"].items()
        }

    if isinstance(result.get("url"), str):
        result["url"] = _sanitize_url(result["url"])

    body = result.get("body")
    if isinstance(body, (bytes, bytearray)):
        # Frameworks pass the raw body as bytes
        body = body.decode("utf-8", errors="replace")

    if isinstance(body, str):
        # json raises ValueError for a number with too many digits, and
        # RecursionError for a body that is nested too deeply.
        try:
            parsed = json.loads(body)
            if isinstance(parsed, (dict, list)):
                _redact_json_fields(parsed)
                result["body"] = json.dumps(parsed, separators=(",", ":"))
            else:
                result["body"] = _redact_text_body(body)
        except (ValueError, TypeError, RecursionError):
            result["body"] = _redact_text_body(body)

    return cast(RequestInput, result)


def redact_http_response_body(body: str) -> str:
    """Redact issued OAuth credentials from a response body before logging it.

    A 200 from the OAuth token endpoint carries the ``access_token`` and
    ``refresh_token`` that were just issued. Both are reusable credentials, so
    logging the response verbatim would let anyone with log access replay them.
    Every other field is preserved so the log stays useful for debugging.

    The body is only re-serialized when something was actually redacted, so a
    body that carries no credentials keeps its original formatting.
    """
    if not isinstance(body, str):
        return body

    # json raises ValueError for a number with too many digits, and
    # RecursionError for a body that is nested too deeply.
    try:
        parsed = json.loads(body)
    except (ValueError, TypeError, RecursionError):
        if _unparsed_json_may_name(body, _SENSITIVE_RESPONSE_BODY_FIELDS):
            return _REDACTED
        return body

    if not isinstance(parsed, (dict, list)):
        return body

    if not _redact_json_fields(parsed, _SENSITIVE_RESPONSE_BODY_FIELDS):
        return body

    return json.dumps(parsed, separators=(",", ":"), ensure_ascii=False)
