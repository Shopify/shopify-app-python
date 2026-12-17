"""
Shared ID Token Format Check

This module provides the format check that every ID token verifier runs before
it decodes a token.
"""

from __future__ import annotations

import re

# Three base64url segments with no padding, joined by dots.
_COMPACT_JWS = re.compile(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")


def is_compact_jws(token: object) -> bool:
    """
    Checks that a token has the format of a compact JWS.

    JWT libraries can decode strings that are not in this format, so a
    signature that verifies does not prove that Shopify issued the string as an
    ID token.

    Args:
        token: The ID token from the request

    Returns:
        bool: True when the token is a string in compact JWS format
    """
    return isinstance(token, str) and _COMPACT_JWS.fullmatch(token) is not None
