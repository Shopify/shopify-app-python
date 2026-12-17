"""
Shared Non-Exchangeable ID Token Verification

This module provides the core ID token verification logic used by both
Checkout UI Extension and Customer Account UI Extension request verification,
where a non-exchangeable ID token is provided in the Authorization header.
"""

from __future__ import annotations

import jwt
from jwt.exceptions import InvalidTokenError, PyJWTError

from ..types import (
    AppConfig,
    IdTokenDetails,
    LogWithReq,
    RequestInput,
    Res,
    ResultWithNonExchangeableIdToken,
)
from ..utils import redact_http_log
from ..utils.headers import _normalize_headers
from ._id_token_format import is_compact_jws


def _verify_non_exchangeable_id_token(
    request: RequestInput, config: AppConfig, request_type: str
) -> ResultWithNonExchangeableIdToken:
    """
    Verifies non-exchangeable ID token requests from Shopify (Checkout UI Extensions, Customer Account UI Extensions, etc.)

    Args:
        request (dict): The request object containing method, headers, url, and body
        config (dict): The app configuration with client_id, client_secret and optional old_client_secret
        request_type (str): The type of request for log messages (e.g., "Checkout UI Extension", "Customer Account UI Extension")

    Returns:
        ResultWithNonExchangeableIdToken: Verification result with id_token details
    """
    req = redact_http_log(request)
    # Validate request object
    method = request.get("method")
    if not isinstance(method, str) or method == "":
        return ResultWithNonExchangeableIdToken(
            ok=False,
            shop=None,
            id_token=None,
            log=LogWithReq(
                code="configuration_error",
                detail="Expected request.method to be a non-empty string",
                req=req,
            ),
            response=Res(
                status=500,
                body="",
                headers={},
            ),
        )

    headers = request.get("headers")
    if not isinstance(headers, dict):
        return ResultWithNonExchangeableIdToken(
            ok=False,
            shop=None,
            id_token=None,
            log=LogWithReq(
                code="configuration_error",
                detail="Expected request.headers to be an object",
                req=req,
            ),
            response=Res(
                status=500,
                body="",
                headers={},
            ),
        )
    url = request.get("url", "")

    client_secret = config.get("client_secret", "")
    # ShopifyApp refuses an empty client secret. Refuse it here too: a request
    # signed with an empty key must never verify.
    if not isinstance(client_secret, str) or client_secret == "":
        return ResultWithNonExchangeableIdToken(
            ok=False,
            shop=None,
            id_token=None,
            log=LogWithReq(
                code="configuration_error",
                detail="Expected client_secret to be a non-empty string",
                req=req,
            ),
            response=Res(status=500, body="", headers={}),
        )
    old_client_secret = config.get("old_client_secret")
    client_id = config.get("client_id", "")

    # Normalize headers for case-insensitive comparison
    normalized_headers = _normalize_headers(headers)

    # Handle OPTIONS requests for CORS preflight
    if method == "OPTIONS":
        origin = normalized_headers.get("origin", "")
        # If Origin is different from app URL, return CORS headers.
        # An Origin header with an invalid value is handled as missing.
        if isinstance(origin, str) and origin and origin != url:
            return ResultWithNonExchangeableIdToken(
                # A preflight carries no ID token, so it is not a verified request
                ok=False,
                shop=None,
                id_token=None,
                log=LogWithReq(
                    code="options_request",
                    detail="OPTIONS request handled for CORS preflight. Respond 204 No Content using the provided response.",
                    req=req,
                ),
                response=Res(
                    status=204,
                    body="",
                    headers={
                        "Access-Control-Max-Age": "7200",
                        "Access-Control-Allow-Origin": "*",
                        "Access-Control-Expose-Headers": "X-Shopify-API-Request-Failure-Reauthorize-Url",
                        "Access-Control-Allow-Headers": "Authorization, Content-Type",
                    },
                ),
            )

    # Check for Authorization header
    if "authorization" not in normalized_headers:
        return ResultWithNonExchangeableIdToken(
            ok=False,
            shop=None,
            id_token=None,
            log=LogWithReq(
                code="missing_authorization_header",
                detail="Required `Authorization` header is missing. Respond 401 Unauthorized using the provided response.",
                req=req,
            ),
            response=Res(
                status=401,
                body="Unauthorized",
                headers={},
            ),
        )

    # Extract the Bearer token. An Authorization header with an invalid value
    # is not a string.
    auth_header = normalized_headers["authorization"]
    if not isinstance(auth_header, str) or not auth_header.startswith("Bearer "):
        return ResultWithNonExchangeableIdToken(
            ok=False,
            shop=None,
            id_token=None,
            log=LogWithReq(
                code="invalid_id_token",
                detail="ID token verification failed. Respond 401 Unauthorized using the provided response.",
                req=req,
            ),
            response=Res(
                status=401,
                body="Unauthorized",
                headers={},
            ),
        )

    id_token = auth_header[7:]  # Remove "Bearer " prefix

    # Try to verify with old secret first (if provided), then new secret
    payload = None
    matched_secret = None
    verification_error = None

    secrets_to_try = []
    if old_client_secret:
        secrets_to_try.append(old_client_secret)
    secrets_to_try.append(client_secret)

    for secret in secrets_to_try:
        try:
            if not is_compact_jws(id_token):
                raise InvalidTokenError("ID token is not a compact JWS")
            payload = jwt.decode(
                id_token,
                secret,
                algorithms=["HS256"],
                leeway=10,  # Clock tolerance of 10 seconds
                options={
                    "verify_aud": False,  # We'll verify manually below
                },
            )
            matched_secret = secret
            break  # Successfully decoded
        except (PyJWTError, RecursionError) as e:
            verification_error = e
            continue  # Try next secret

    if payload is None:
        # Determine if it was an expiration error
        error_code = "invalid_id_token"
        if verification_error and "expired" in str(verification_error).lower():
            error_code = "expired_id_token"
            detail_msg = "ID token has expired. Respond 401 Unauthorized using the provided response."
        else:
            detail_msg = "ID token verification failed. Respond 401 Unauthorized using the provided response."

        return ResultWithNonExchangeableIdToken(
            ok=False,
            shop=None,
            id_token=None,
            log=LogWithReq(
                code=error_code,
                detail=detail_msg,
                req=req,
            ),
            response=Res(
                status=401,
                body="Unauthorized",
                headers={},
            ),
        )

    # Verify the audience claim matches the clientId
    token_aud = payload.get("aud")
    if token_aud != client_id:
        return ResultWithNonExchangeableIdToken(
            ok=False,
            shop=None,
            id_token=None,
            log=LogWithReq(
                code="invalid_aud",
                detail="ID token audience (aud) claim does not match clientId. Respond 401 Unauthorized using the provided response.",
                req=req,
            ),
            response=Res(
                status=401,
                body="Unauthorized",
                headers={},
            ),
        )

    # The shop's admin issues the ID tokens for App Home, Admin UI Extension and
    # POS UI Extension requests, with the same client secret and aud. Their sub
    # claim is a staff user, not a customer.
    issuer = payload.get("iss")
    if isinstance(issuer, str) and issuer.endswith("/admin"):
        return ResultWithNonExchangeableIdToken(
            ok=False,
            shop=None,
            id_token=None,
            log=LogWithReq(
                code="invalid_id_token",
                detail="ID token verification failed. Respond 401 Unauthorized using the provided response.",
                req=req,
            ),
            response=Res(
                status=401,
                body="Unauthorized",
                headers={},
            ),
        )

    # Extract shop from dest claim
    dest = payload.get("dest", "")
    shop = dest.replace("https://", "").replace(".myshopify.com", "") if dest else ""

    return ResultWithNonExchangeableIdToken(
        ok=True,
        shop=shop,
        id_token=IdTokenDetails(
            exchangeable=False,
            token=id_token,
            claims=payload,
        ),
        log=LogWithReq(
            code="verified",
            detail=f"{request_type} request verified. Proceed with business logic.",
            req=req,
            secret_used=(
                "client_secret"
                if matched_secret == client_secret
                else "old_client_secret"
            ),
        ),
        response=Res(
            status=200,
            body="",
            headers={},
        ),
    )
