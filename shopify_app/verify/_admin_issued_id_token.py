"""
Shared Admin-Issued ID Token Check

This module provides the check used by the request types that only accept an ID
token issued by the shop's admin: App Home, Admin UI Extension and POS UI
Extension requests.

Shopify signs Checkout and Customer Account UI Extension ID tokens with the same
client secret and the same `aud` as admin ID tokens, so only the issuer tells
them apart.
"""

from __future__ import annotations

from typing import Any, Dict, NamedTuple, Optional
from urllib.parse import urlsplit


class AdminIssuedIdToken(NamedTuple):
    """The shop an admin-issued ID token was issued for."""

    shop: str
    host: str


def verify_admin_issued_id_token(
    payload: Dict[str, Any],
) -> Optional[AdminIssuedIdToken]:
    """
    Reads the shop from an ID token, or returns None when the shop's admin did
    not issue it.

    `dest` must be an absolute `https://` URL that is nothing but its origin: no
    path, query string, fragment, user name, password or port. `iss` must be
    that origin with `/admin` appended.

    Args:
        payload (dict): The decoded ID token claims

    Returns:
        Optional[AdminIssuedIdToken]: The shop and host of a token the shop's
        admin issued, or None
    """
    dest = payload.get("dest")
    if not isinstance(dest, str):
        return None

    try:
        parts = urlsplit(dest)
        host = parts.hostname
        port = parts.port
    except ValueError:
        return None

    if parts.scheme != "https" or not host or port is not None:
        return None
    if parts.username is not None or parts.password is not None:
        return None
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        return None

    origin = f"https://{host}"
    if dest not in (origin, f"{origin}/"):
        return None

    issuer = payload.get("iss")
    if not isinstance(issuer, str):
        return None
    if issuer not in (f"{origin}/admin", f"{host}/admin"):
        return None

    return AdminIssuedIdToken(shop=host.replace(".myshopify.com", ""), host=host)
