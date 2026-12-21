"""OpenSSL version check for post-quantum TLS."""

from __future__ import annotations

import ssl
import threading
import warnings
from typing import Tuple

# OpenSSL 3.5 is the first release whose default TLS groups offer the
# post-quantum hybrid key exchange X25519MLKEM768.
_POST_QUANTUM_TLS_OPENSSL_VERSION: Tuple[int, int] = (3, 5)

_warning_lock = threading.Lock()
_warned = False


class OpenSSLVersionWarning(UserWarning):
    """Warned when Python's OpenSSL is older than 3.5 (no post-quantum TLS)."""


def _get_openssl_version() -> Tuple[str, Tuple[int, ...]]:
    version_text = getattr(ssl, "OPENSSL_VERSION", "")
    version_info = getattr(ssl, "OPENSSL_VERSION_INFO", ())
    return (
        version_text if isinstance(version_text, str) else "",
        version_info if isinstance(version_info, tuple) else (),
    )


def _is_openssl_older_than_post_quantum_tls(
    version_text: str, version_info: Tuple[int, ...]
) -> bool:
    # Only OpenSSL is checked. Other libraries (such as LibreSSL, BoringSSL,
    # and AWS-LC) use different release numbering and often expose a legacy
    # compatibility OPENSSL_VERSION_INFO tuple.
    if not version_text.startswith("OpenSSL "):
        return False
    if len(version_info) < 2:
        return False
    major, minor = version_info[0], version_info[1]
    if (
        not isinstance(major, int)
        or isinstance(major, bool)
        or not isinstance(minor, int)
        or isinstance(minor, bool)
    ):
        return False
    return (major, minor) < _POST_QUANTUM_TLS_OPENSSL_VERSION


def _format_warning_message(version_text: str) -> str:
    return (
        f"Python uses {version_text} for TLS. With OpenSSL older than 3.5, "
        "TLS connections to Shopify do not use post-quantum key exchange "
        "(X25519MLKEM768). To fix this, use a Python linked with OpenSSL "
        "3.5 or newer. To silence this warning, pass "
        "openssl_version_warning=False to ShopifyApp or filter "
        "shopify_app.OpenSSLVersionWarning."
    )


def _warn_if_openssl_lacks_post_quantum_tls(*, stacklevel: int = 2) -> None:
    """Warn once per process when Python's OpenSSL is older than 3.5."""
    global _warned

    message = None
    with _warning_lock:
        if _warned:
            return

        version_text, version_info = _get_openssl_version()
        if not _is_openssl_older_than_post_quantum_tls(version_text, version_info):
            return

        _warned = True
        message = _format_warning_message(version_text)

    if message is not None:
        warnings.warn(message, OpenSSLVersionWarning, stacklevel=stacklevel)
