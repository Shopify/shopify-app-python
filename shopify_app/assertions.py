"""
Shopify Client Assertions

Create one signed JWT for client authentication on the ``client_credentials``
grant. This is a standalone helper: it needs no ``ShopifyApp`` instance, no
client secret, no ID token and no network access.

Asymmetric signing support is optional, so this module is never imported from
the package root. Import it explicitly and install the extra that provides the
signing support. Sign new keys with ML-DSA-65 (Python 3.9.2 or later and
cryptography 48 or later, which the ``assertions-pq`` extra installs), or with
RS256 and an RSA key of 3072 bits or more:

.. code-block:: bash

    pip install "shopifyapp[assertions-pq]"  # ML-DSA-65, RS256 and ES256
    pip install "shopifyapp[assertions]"  # RS256 and ES256

.. code-block:: python

    from shopify_app.assertions import create_client_assertion

    assertion = create_client_assertion(
        shop="shop-name",
        client_id=client_id,
        kid="registered-key-id",
        private_key=private_key,
    )
    result = shopify.exchange_using_client_credentials(
        shop="shop-name", client_assertion=assertion
    )
"""

from __future__ import annotations

import json
import secrets
import threading
import time
import warnings
from typing import TYPE_CHECKING, Dict, Optional, Set, Tuple, Union, cast

import jwt
from jwt.utils import base64url_encode

from .utils.shop import _is_valid_shop_name

if TYPE_CHECKING:
    from cryptography.hazmat.primitives.asymmetric import ec as _ec
    from cryptography.hazmat.primitives.asymmetric import mldsa as _mldsa
    from cryptography.hazmat.primitives.asymmetric import rsa as _rsa

    NativePrivateSigningKey = Union[
        _mldsa.MLDSA65PrivateKey, _rsa.RSAPrivateKey, _ec.EllipticCurvePrivateKey
    ]
else:
    NativePrivateSigningKey = object

__all__ = [
    "ClientAssertionError",
    "ClientAssertionArgumentError",
    "ClientAssertionSigningError",
    "ClientAssertionSigningUnavailableError",
    "ClientAssertionDeprecationWarning",
    "create_client_assertion",
]

DEFAULT_LIFETIME_SECONDS = 60
MAX_LIFETIME_SECONDS = 300

_ML_DSA_65 = "ML-DSA-65"
_MINIMUM_RSA_KEY_SIZE = 2048
_RECOMMENDED_RSA_KEY_SIZE = 3072
_P256_CURVE_NAMES = frozenset({"secp256r1", "prime256v1", "p-256"})
_AUDIENCE_TEMPLATE = "https://{shop}.myshopify.com/admin/oauth/access_token"
_JTI_BYTES = 32
_SIGNING_EXTRA_MESSAGE = (
    "Asymmetric signing support is not installed. "
    'Install the optional signing support with: pip install "shopifyapp[assertions]"'
)

_DEPRECATED_KEY_KIND_ES256 = "es256"
_DEPRECATED_KEY_KIND_RSA_BELOW_3072 = "rsa_below_3072"
_DEPRECATED_KEY_MESSAGES: Dict[str, str] = {
    _DEPRECATED_KEY_KIND_ES256: (
        "Signing Shopify client assertions with ES256 is deprecated. "
        "Rotate to an ML-DSA-65 key or an RSA key of at least 3072 bits. "
        "To silence this warning, filter "
        "shopify_app.assertions.ClientAssertionDeprecationWarning "
        "with Python's warnings module."
    ),
    _DEPRECATED_KEY_KIND_RSA_BELOW_3072: (
        "Signing Shopify client assertions with an RSA key shorter than "
        "3072 bits is deprecated. Rotate to an ML-DSA-65 key or an RSA key "
        "of at least 3072 bits. To silence this warning, filter "
        "shopify_app.assertions.ClientAssertionDeprecationWarning "
        "with Python's warnings module."
    ),
}

_deprecation_warning_lock = threading.Lock()
_warned_deprecated_key_kinds: Set[str] = set()


class ClientAssertionError(Exception):
    """Base class for this package's own client-assertion failures.

    Python raises TypeError for an unsupported or missing keyword argument,
    which is outside this hierarchy.
    """


class ClientAssertionArgumentError(ClientAssertionError, ValueError):
    """An input value is not valid for signing."""


class ClientAssertionSigningError(ClientAssertionError, RuntimeError):
    """The signing library could not perform the selected operation."""


class ClientAssertionSigningUnavailableError(ClientAssertionError, RuntimeError):
    """The optional asymmetric signing support is not installed or enabled."""


class ClientAssertionDeprecationWarning(UserWarning):
    """Warned when signing client assertions with ES256 or RSA < 3072 bits."""


def create_client_assertion(
    *,
    shop: str,
    client_id: str,
    kid: str,
    private_key: "NativePrivateSigningKey",
    lifetime_seconds: int = DEFAULT_LIFETIME_SECONDS,
) -> str:
    """Create one signed client assertion for the client-credentials grant.

    Args:
        shop (str): The shop name before ``.myshopify.com`` (e.g., "shop-name").
        client_id (str): The app client ID. Used unchanged as ``iss`` and ``sub``.
        kid (str): The identifier registered for the public key.
        private_key: An already-loaded ML-DSA-65, RSA (2048 bits or more) or
            EC P-256 private key object. Use ML-DSA-65 for new keys, or RSA
            with 3072 bits or more. Serialized keys, JWKs, passphrases, shared
            secrets, public keys and signer callbacks are rejected.
        lifetime_seconds (int): Assertion lifetime in seconds. Default 60,
            minimum 1, maximum 300.

    Returns:
        str: The compact JWT to pass as ``client_assertion`` to one
        client-credentials exchange call.

    Raises:
        ClientAssertionArgumentError: An input or key is not valid.
        ClientAssertionSigningUnavailableError: Signing support is unavailable.
        ClientAssertionSigningError: The signing library failed.
        TypeError: An unsupported or missing keyword argument, raised by
            Python's argument binding before this function runs.
    """
    if not _is_valid_shop_name(shop):
        raise ClientAssertionArgumentError(
            "Expected shop to be a valid shop name (e.g., 'shop-name')"
        )

    validated_client_id = _validated_identity(client_id, "clientId")
    validated_kid = _validated_identity(kid, "kid")
    lifetime = _validated_lifetime_seconds(lifetime_seconds)
    algorithm, deprecated_key_kind = _algorithm_for_key(private_key)

    issued_at = int(time.time())
    claims: Dict[str, Union[str, int]] = {
        "iss": validated_client_id,
        "sub": validated_client_id,
        "aud": _AUDIENCE_TEMPLATE.format(shop=shop.lower()),
        "iat": issued_at,
        "exp": issued_at + lifetime,
        "jti": secrets.token_urlsafe(_JTI_BYTES),
    }

    try:
        assertion = _encode(
            claims, private_key, algorithm, {"kid": validated_kid, "typ": "JWT"}
        )
    except Exception:
        # Chained exceptions also appear in ordinary traceback logging.
        raise ClientAssertionSigningError(
            "Failed to sign the client assertion with the supplied private key"
        ) from None

    if deprecated_key_kind is not None:
        _warn_deprecated_key(deprecated_key_kind, stacklevel=3)

    return assertion


def _validated_identity(value: str, name: str) -> str:
    """Return a non-blank string value unchanged, or raise."""
    if not isinstance(value, str) or not value.strip():
        raise ClientAssertionArgumentError(
            "Expected {name} to be a non-empty string".format(name=name)
        )
    return value


def _validated_lifetime_seconds(value: object) -> int:
    """Return the validated lifetime in seconds, without coercing other types."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ClientAssertionArgumentError(
            "Expected lifetimeSeconds to be an integer from 1 to 300"
        )
    if value < 1 or value > MAX_LIFETIME_SECONDS:
        raise ClientAssertionArgumentError(
            "Expected lifetimeSeconds to be an integer from 1 to 300"
        )
    return value


def _algorithm_for_key(private_key: object) -> Tuple[str, Optional[str]]:
    """Select the algorithm and optional deprecation key kind for the key."""
    try:
        from cryptography.hazmat.primitives.asymmetric import ec, rsa
    except ImportError:
        raise ClientAssertionSigningUnavailableError(_SIGNING_EXTRA_MESSAGE) from None

    parameter_set = _ml_dsa_parameter_set(private_key)
    if parameter_set == _ML_DSA_65:
        return _ML_DSA_65, None
    if parameter_set is not None:
        raise ClientAssertionArgumentError(
            "Expected an ML-DSA private key to use the ML-DSA-65 parameter set"
        )

    if isinstance(private_key, rsa.RSAPrivateKey):
        if private_key.key_size < _MINIMUM_RSA_KEY_SIZE:
            raise ClientAssertionArgumentError(
                "Expected privateKey to be an RSA private key of at least " "2048 bits"
            )
        deprecated_kind = (
            _DEPRECATED_KEY_KIND_RSA_BELOW_3072
            if private_key.key_size < _RECOMMENDED_RSA_KEY_SIZE
            else None
        )
        return "RS256", deprecated_kind

    if isinstance(private_key, ec.EllipticCurvePrivateKey):
        if not (
            isinstance(private_key.curve, ec.SECP256R1)
            or private_key.curve.name.lower() in _P256_CURVE_NAMES
        ):
            raise ClientAssertionArgumentError(
                "Expected privateKey to be an EC private key on the P-256 curve"
            )
        return "ES256", _DEPRECATED_KEY_KIND_ES256

    raise ClientAssertionArgumentError(
        "Expected privateKey to be a native ML-DSA-65, RSA or EC P-256 private key "
        "object"
    )


def _ml_dsa_parameter_set(private_key: object) -> Optional[str]:
    """Return the parameter set of a native ML-DSA private key, else None."""
    try:
        # cryptography 47 added this module. Its wheels load ML-DSA keys from
        # cryptography 48 on, so before that no ML-DSA key object exists.
        from cryptography.hazmat.primitives.asymmetric import mldsa
    except ImportError:
        return None

    if isinstance(private_key, mldsa.MLDSA65PrivateKey):
        return _ML_DSA_65
    if isinstance(private_key, mldsa.MLDSA44PrivateKey):
        return "ML-DSA-44"
    if isinstance(private_key, mldsa.MLDSA87PrivateKey):
        return "ML-DSA-87"
    return None


def _encode(
    claims: Dict[str, Union[str, int]],
    private_key: "NativePrivateSigningKey",
    algorithm: str,
    headers: Dict[str, str],
) -> str:
    """Sign the claims with the key that ``_algorithm_for_key`` validated.

    The algorithm that it selected decides the encoder: ``_algorithm_for_key``
    returns ML-DSA-65 only for an ML-DSA-65 key, and RS256 or ES256 only for an
    RSA or EC P-256 key, which ``jwt.encode`` signs.
    """
    if algorithm == _ML_DSA_65:
        return _encode_ml_dsa_65(
            claims, cast("_mldsa.MLDSA65PrivateKey", private_key), headers
        )
    return jwt.encode(
        claims,
        cast("Union[_rsa.RSAPrivateKey, _ec.EllipticCurvePrivateKey]", private_key),
        algorithm=algorithm,
        headers=headers,
    )


def _encode_ml_dsa_65(
    claims: Dict[str, Union[str, int]],
    private_key: "_mldsa.MLDSA65PrivateKey",
    headers: Dict[str, str],
) -> str:
    """Build and sign the compact JWT with ML-DSA-65 (RFC 9964).

    PyJWT has no ML-DSA algorithm, and ``jwt.register_algorithm`` fails when
    the name is already registered (by the app or a later PyJWT). So this
    builds the JWT with PyJWT's encoder, the same header and payload JSON as
    ``jwt.encode``, and the signature of the crypto library.
    """
    header = json.dumps(
        {"alg": _ML_DSA_65, **headers}, separators=(",", ":"), sort_keys=True
    )
    payload = json.dumps(claims, separators=(",", ":"))
    signing_input = b".".join(
        base64url_encode(segment.encode("utf-8")) for segment in (header, payload)
    )
    # No context argument: pure ML-DSA with the empty context string, which
    # is what Shopify verifies.
    signature = private_key.sign(signing_input)
    return (signing_input + b"." + base64url_encode(signature)).decode("ascii")


def _warn_deprecated_key(key_kind: str, *, stacklevel: int = 2) -> None:
    """Emit a deprecation warning once per process for each deprecated key kind."""
    message = _DEPRECATED_KEY_MESSAGES.get(key_kind)
    if message is None:
        return

    with _deprecation_warning_lock:
        if key_kind in _warned_deprecated_key_kinds:
            return
        _warned_deprecated_key_kinds.add(key_kind)

    warnings.warn(message, ClientAssertionDeprecationWarning, stacklevel=stacklevel)
