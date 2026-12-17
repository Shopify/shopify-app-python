"""
Shopify Admin UI Extension Verification

This module provides functions to verify Shopify Admin UI Extension requests.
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
    ResultWithExchangeableIdToken,
)
from ..utils import redact_http_log
from ..utils.headers import _normalize_headers
from ._admin_issued_id_token import verify_admin_issued_id_token
from ._id_token_format import is_compact_jws


def verify_admin_ui_ext_req(
    request: RequestInput, config: AppConfig
) -> ResultWithExchangeableIdToken:
    """
    Verifies requests coming from Shopify Admin UI Extensions.

    Args:
        request (dict): The request object containing method, headers, url, and body
        config (dict): The app configuration with client_id, client_secret and optional old_client_secret

    Returns:
        ResultWithExchangeableIdToken: Verification result with exchangeable ID token
    """
    req = redact_http_log(request)
    # Validate request object
    method = request.get("method")
    if not isinstance(method, str) or method == "":
        return ResultWithExchangeableIdToken(
            ok=False,
            shop=None,
            log=LogWithReq(
                code="configuration_error",
                detail="Expected request.method to be a non-empty string",
                req=req,
            ),
            response=Res(status=500, body="", headers={}),
            user_id=None,
            id_token=None,
            invalid_token_response=None,
        )

    headers = request.get("headers")
    if not isinstance(headers, dict):
        return ResultWithExchangeableIdToken(
            ok=False,
            shop=None,
            log=LogWithReq(
                code="configuration_error",
                detail="Expected request.headers to be an object",
                req=req,
            ),
            response=Res(status=500, body="", headers={}),
            user_id=None,
            id_token=None,
            invalid_token_response=None,
        )

    url = request.get("url")
    if not isinstance(url, str) or url == "":
        return ResultWithExchangeableIdToken(
            ok=False,
            shop=None,
            log=LogWithReq(
                code="configuration_error",
                detail="Expected request.url to be a non-empty string",
                req=req,
            ),
            response=Res(status=500, body="", headers={}),
            user_id=None,
            id_token=None,
            invalid_token_response=None,
        )

    client_secret = config.get("client_secret", "")
    # ShopifyApp refuses an empty client secret. Refuse it here too: a request
    # signed with an empty key must never verify.
    if not isinstance(client_secret, str) or client_secret == "":
        return ResultWithExchangeableIdToken(
            ok=False,
            shop=None,
            log=LogWithReq(
                code="configuration_error",
                detail="Expected client_secret to be a non-empty string",
                req=req,
            ),
            response=Res(status=500, body="", headers={}),
            user_id=None,
            id_token=None,
            invalid_token_response=None,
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
            return ResultWithExchangeableIdToken(
                # A preflight carries no ID token, so it is not a verified request
                ok=False,
                shop=None,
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
                        "Access-Control-Expose-Headers": "X-Shopify-Retry-Invalid-Session-Request",
                        "Access-Control-Allow-Headers": "Authorization, Content-Type",
                    },
                ),
                user_id=None,
                id_token=None,
                invalid_token_response=None,
            )

    # Check for Authorization header
    if "authorization" not in normalized_headers:
        return ResultWithExchangeableIdToken(
            ok=False,
            shop=None,
            log=LogWithReq(
                code="missing_authorization_header",
                detail="Required `Authorization` header is missing. Respond 401 Unauthorized using the provided response.",
                req=req,
            ),
            response=Res(status=401, body="Unauthorized", headers={}),
            user_id=None,
            id_token=None,
            invalid_token_response=None,
        )

    # Extract the Bearer token. An Authorization header with an invalid value
    # is not a string.
    auth_header = normalized_headers["authorization"]
    if not isinstance(auth_header, str) or not auth_header.startswith("Bearer "):
        return ResultWithExchangeableIdToken(
            ok=False,
            shop=None,
            log=LogWithReq(
                code="invalid_id_token",
                detail="ID token verification failed. Respond 401 Unauthorized using the provided response.",
                req=req,
            ),
            response=Res(
                status=401,
                body="Unauthorized",
                headers={"X-Shopify-Retry-Invalid-Session-Request": "1"},
            ),
            user_id=None,
            id_token=None,
            invalid_token_response=None,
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
                    # We need to verify the audience claim for Admin UI Extension tokens
                    "verify_aud": False,  # We'll manually verify below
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

        return ResultWithExchangeableIdToken(
            ok=False,
            shop=None,
            log=LogWithReq(code=error_code, detail=detail_msg, req=req),
            response=Res(
                status=401,
                body="Unauthorized",
                headers={"X-Shopify-Retry-Invalid-Session-Request": "1"},
            ),
            user_id=None,
            id_token=None,
            invalid_token_response=None,
        )

    # Verify the audience (aud) matches the clientId
    token_aud = payload.get("aud", "")
    if token_aud != client_id:
        return ResultWithExchangeableIdToken(
            ok=False,
            shop=None,
            log=LogWithReq(
                code="invalid_aud",
                detail="ID token audience (aud) claim does not match clientId. Respond 401 Unauthorized using the provided response.",
                req=req,
            ),
            response=Res(
                status=401,
                body="Unauthorized",
                headers={"X-Shopify-Retry-Invalid-Session-Request": "1"},
            ),
            user_id=None,
            id_token=None,
            invalid_token_response=None,
        )

    # Verify the ID token was issued by the shop's admin
    admin_issued = verify_admin_issued_id_token(payload)
    if admin_issued is None:
        return ResultWithExchangeableIdToken(
            ok=False,
            shop=None,
            log=LogWithReq(
                code="invalid_id_token",
                detail="ID token verification failed. Respond 401 Unauthorized using the provided response.",
                req=req,
            ),
            response=Res(
                status=401,
                body="Unauthorized",
                headers={"X-Shopify-Retry-Invalid-Session-Request": "1"},
            ),
            user_id=None,
            id_token=None,
            invalid_token_response=None,
        )

    # Extract user_id from sub claim
    user_id = payload.get("sub")

    return ResultWithExchangeableIdToken(
        ok=True,
        shop=admin_issued.shop,
        log=LogWithReq(
            code="verified",
            detail="Admin UI Extension request verified. Proceed with business logic.",
            req=req,
            secret_used=(
                "client_secret"
                if matched_secret == client_secret
                else "old_client_secret"
            ),
        ),
        response=Res(status=200, body="", headers={}),
        user_id=user_id,
        id_token=IdTokenDetails(
            exchangeable=True,
            token=id_token,
            claims=payload,
        ),
        invalid_token_response=Res(
            status=401,
            body="",
            headers={"X-Shopify-Retry-Invalid-Session-Request": "1"},
        ),
    )
