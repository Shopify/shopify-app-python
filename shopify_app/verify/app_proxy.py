"""
Shopify App Proxy Verification

This module provides functions to verify Shopify App Proxy requests.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import time
from typing import Any, Dict, List, Literal, Optional, Union
from urllib.parse import parse_qs, urlparse

from ..types import (
    AppConfig,
    LogWithReq,
    RequestInput,
    Res,
    ResultWithLoggedInCustomerId,
)
from ..utils import redact_http_log
from ..utils.compare import _constant_time_equals
from ..utils.shop import _is_valid_shop_domain, _starts_with_valid_shop_domain

# Shopify adds these to every App Proxy request, each one time
_SHOPIFY_PARAMS = ("logged_in_customer_id", "path_prefix", "shop", "timestamp")


def verify_app_proxy_req(
    request: RequestInput, config: AppConfig
) -> ResultWithLoggedInCustomerId:
    """
    Verifies requests coming from Shopify App Proxy.

    Args:
        request (dict): The request object containing method, headers, url, and body
        config (dict): The app configuration with client_secret and optional old_client_secret

    Returns:
        ResultWithLoggedInCustomerId: Verification result with logged_in_customer_id
    """
    req = redact_http_log(request)
    # Validate request object
    url = request.get("url")
    if not isinstance(url, str) or url == "":
        return ResultWithLoggedInCustomerId(
            ok=False,
            shop=None,
            logged_in_customer_id=None,
            log=LogWithReq(
                code="configuration_error",
                detail="Expected request.url to be a non-empty string",
                req=req,
            ),
            response=Res(
                status=500,
                body="",
                headers={},
            ),
        )

    client_secret = config.get("client_secret", "")
    # ShopifyApp refuses an empty client secret. Refuse it here too: a request
    # signed with an empty key must never verify.
    if not isinstance(client_secret, str) or client_secret == "":
        return ResultWithLoggedInCustomerId(
            ok=False,
            shop=None,
            logged_in_customer_id=None,
            log=LogWithReq(
                code="configuration_error",
                detail="Expected client_secret to be a non-empty string",
                req=req,
            ),
            response=Res(status=500, body="", headers={}),
        )
    old_client_secret = config.get("old_client_secret")

    # Parse query parameters from URL
    parsed_url = urlparse(url)
    query_params = parse_qs(parsed_url.query, keep_blank_values=True)

    # Convert lists to single values (parse_qs returns lists)
    # Keep arrays as arrays if they have multiple values
    params: Dict[str, Union[str, List[str]]] = {}
    for key, value in query_params.items():
        if len(value) == 1:
            params[key] = value[0]
        else:
            params[key] = value

    # Reject requests with multiple shop URL params
    if isinstance(params.get("shop"), list):
        return ResultWithLoggedInCustomerId(
            ok=False,
            shop=None,
            logged_in_customer_id=None,
            log=LogWithReq(
                code="multiple_shop_parameters",
                detail="Request has multiple `shop` query parameters. Respond 401 Unauthorized using the provided response.",
                req=req,
            ),
            response=Res(
                status=401,
                body="Unauthorized",
                headers={},
            ),
        )

    # Reject requests that repeat a param that Shopify adds one time
    if any(isinstance(params.get(name), list) for name in _SHOPIFY_PARAMS):
        return ResultWithLoggedInCustomerId(
            ok=False,
            shop=None,
            logged_in_customer_id=None,
            log=LogWithReq(
                code="repeated_parameter",
                detail="Request repeats a query parameter that Shopify adds one time. Respond 401 Unauthorized using the provided response.",
                req=req,
            ),
            response=Res(
                status=401,
                body="Unauthorized",
                headers={},
            ),
        )

    # Check for missing timestamp
    if "timestamp" not in params:
        return ResultWithLoggedInCustomerId(
            ok=False,
            shop=None,
            logged_in_customer_id=None,
            log=LogWithReq(
                code="missing_timestamp",
                detail="Required `timestamp` query parameter is missing. Respond 401 Unauthorized using the provided response.",
                req=req,
            ),
            response=Res(
                status=401,
                body="Unauthorized",
                headers={},
            ),
        )

    # Check timestamp is not too old (prevents replay attacks)
    try:
        timestamp_val = params["timestamp"]
        timestamp_str = (
            timestamp_val if isinstance(timestamp_val, str) else timestamp_val[0]
        )
        # Shopify sends the timestamp as ASCII digits. int() also accepts a
        # sign, underscores, surrounding whitespace and non-ASCII digits.
        if not re.fullmatch(r"[0-9]+", timestamp_str):
            raise ValueError("timestamp is not all ASCII digits")
        timestamp = int(timestamp_str)
        current_time = int(time.time())
        time_diff = abs(current_time - timestamp)

        if time_diff > 90:
            return ResultWithLoggedInCustomerId(
                ok=False,
                shop=None,
                logged_in_customer_id=None,
                log=LogWithReq(
                    code="timestamp_too_old",
                    detail="The `timestamp` query parameter is more than 90 seconds old. Respond 401 Unauthorized using the provided response.",
                    req=req,
                ),
                response=Res(
                    status=401,
                    body="Unauthorized",
                    headers={},
                ),
            )
    except (ValueError, TypeError):
        return ResultWithLoggedInCustomerId(
            ok=False,
            shop=None,
            logged_in_customer_id=None,
            log=LogWithReq(
                code="invalid_timestamp",
                detail="The `timestamp` query parameter is not a valid integer. Respond 401 Unauthorized using the provided response.",
                req=req,
            ),
            response=Res(
                status=401,
                body="Unauthorized",
                headers={},
            ),
        )

    # Check for missing signature
    if "signature" not in params or not isinstance(params["signature"], str):
        return ResultWithLoggedInCustomerId(
            ok=False,
            shop=None,
            logged_in_customer_id=None,
            log=LogWithReq(
                code="missing_signature",
                detail="Required `signature` query parameter is missing. Respond 401 Unauthorized using the provided response.",
                req=req,
            ),
            response=Res(
                status=401,
                body="Unauthorized",
                headers={},
            ),
        )

    # Extract and remove signature from params
    sig_val = params.pop("signature")
    received_signature = sig_val if isinstance(sig_val, str) else sig_val[0]

    # Generate param string
    param_string = _generate_param_string(params)

    # The signed string joins the key=value entries with no separator, so text
    # in other params can stand in for a param that Shopify adds.
    if not _shopify_params_unambiguous(param_string, params):
        return ResultWithLoggedInCustomerId(
            ok=False,
            shop=None,
            logged_in_customer_id=None,
            log=LogWithReq(
                code="ambiguous_parameter",
                detail="The signed string can be split into query parameters in more than one way. Respond 401 Unauthorized using the provided response.",
                req=req,
            ),
            response=Res(
                status=401,
                body="Unauthorized",
                headers={},
            ),
        )

    # Calculate HMAC
    def calculate_hmac_hex(secret: str) -> str:
        """Calculate HMAC-SHA256 in hexadecimal format."""
        return hmac.new(
            secret.encode("utf-8"), param_string.encode("utf-8"), hashlib.sha256
        ).hexdigest()

    # Try current secret first
    calculated_hmac = calculate_hmac_hex(client_secret)
    signature_valid = _constant_time_equals(received_signature, calculated_hmac)
    secret_used: Literal["client_secret", "old_client_secret"] = "client_secret"

    # If current secret fails and old secret is provided, try old secret
    if not signature_valid and old_client_secret:
        calculated_hmac_old = calculate_hmac_hex(old_client_secret)
        signature_valid = _constant_time_equals(received_signature, calculated_hmac_old)
        secret_used = "old_client_secret"

    if not signature_valid:
        return ResultWithLoggedInCustomerId(
            ok=False,
            shop=None,
            logged_in_customer_id=None,
            log=LogWithReq(
                code="invalid_signature",
                detail="`signature` query parameter does not match the expected HMAC. Respond 401 Unauthorized using the provided response.",
                req=req,
            ),
            response=Res(
                status=401,
                body="Unauthorized",
                headers={},
            ),
        )

    # The signed string does not mark where a value ends, so reject a shop
    # that is not exactly a shop domain
    if "shop" in params and not _is_valid_shop_domain(params["shop"]):
        return ResultWithLoggedInCustomerId(
            ok=False,
            shop=None,
            logged_in_customer_id=None,
            log=LogWithReq(
                code="invalid_shop",
                detail="The `shop` query parameter is not a valid shop domain. Respond 401 Unauthorized using the provided response.",
                req=req,
            ),
            response=Res(
                status=401,
                body="Unauthorized",
                headers={},
            ),
        )

    # Extract shop by removing .myshopify.com suffix from the shop param
    shop_domain = params.get("shop", "")
    shop: Optional[str] = (
        shop_domain.replace(".myshopify.com", "")
        if isinstance(shop_domain, str)
        else None
    )
    if not shop:
        shop = None

    # For the same reason, reject a customer ID that is not empty or all digits
    customer_id = params.get("logged_in_customer_id", "")
    if not isinstance(customer_id, str) or not re.fullmatch("[0-9]*", customer_id):
        return ResultWithLoggedInCustomerId(
            ok=False,
            shop=None,
            logged_in_customer_id=None,
            log=LogWithReq(
                code="invalid_logged_in_customer_id",
                detail="The `logged_in_customer_id` query parameter is not empty or all digits. Respond 401 Unauthorized using the provided response.",
                req=req,
            ),
            response=Res(
                status=401,
                body="Unauthorized",
                headers={},
            ),
        )

    # Extract logged in customer ID
    logged_in_customer_id_val = params.get("logged_in_customer_id")
    logged_in_customer_id: Optional[str] = (
        logged_in_customer_id_val
        if isinstance(logged_in_customer_id_val, str)
        else (logged_in_customer_id_val[0] if logged_in_customer_id_val else None)
    )

    return ResultWithLoggedInCustomerId(
        ok=True,
        shop=shop,
        logged_in_customer_id=logged_in_customer_id,
        log=LogWithReq(
            code="verified",
            detail="App Proxy request verified successfully. Proceed with business logic.",
            req=req,
            secret_used=secret_used,
        ),
        response=Res(
            status=200,
            body="",
            headers={},
        ),
    )


def _shopify_params_unambiguous(param_string: str, params: Dict[str, Any]) -> bool:
    """Whether the names of the params that Shopify adds can be found in the
    signed string in only one way.

    Sorting puts those params in the order of _SHOPIFY_PARAMS. A name that the
    request does not have must not occur at all. The names that it has must
    occur, in that order, in exactly one way.

    A "shop=" that no valid shop domain follows cannot be the shop of a request
    that passes the shop check, so it is not counted. When the request's own
    shop is not a valid shop domain, every "shop=" is counted: that request is
    rejected in any case.
    """
    present = [name for name in _SHOPIFY_PARAMS if name in params]
    if any(
        f"{name}=" in param_string for name in _SHOPIFY_PARAMS if name not in params
    ):
        return False

    if not present:
        return True

    # ways[i] counts the ways to find the first i names, in order, in the part
    # of the string scanned so far. Two is enough to know the answer.
    only_shops_with_a_domain = _is_valid_shop_domain(params.get("shop"))
    ways = [1] + [0] * len(present)
    for match in re.finditer(f"(?=({'|'.join(present)})=)", param_string):
        name = match.group(1)
        if (
            name == "shop"
            and only_shops_with_a_domain
            and not _starts_with_valid_shop_domain(
                param_string, match.start() + len("shop=")
            )
        ):
            continue
        index = present.index(name)
        ways[index + 1] = min(ways[index + 1] + ways[index], 2)

    return ways[-1] == 1


def _generate_param_string(params: Dict[str, Any]) -> str:
    """
    Generate the param string for HMAC calculation.

    Stringifies and sorts params according to Shopify's spec:
    - Separate key & value using =
    - No separators between key-value pairs
    - Array values are comma-separated
    - The complete key=value entries are sorted by their UTF-8 bytes

    Args:
        params (dict): Query parameters (without signature)

    Returns:
        str: Stringified params for HMAC calculation
    """
    # Build the entries first: a sort of the keys alone puts "a=1" before
    # "a-b=2", but Shopify signs "a-b=2a=1"
    entries: List[str] = []
    for key, value in params.items():
        if isinstance(value, list):
            # Arrays are stringified as comma-separated values
            entries.append(f"{key}={','.join(value)}")
        else:
            entries.append(f"{key}={value}")

    # Sort by UTF-8 bytes, as the contract says (the same as code point order
    # for a Python str)
    entries.sort(key=lambda entry: entry.encode("utf-8"))

    return "".join(entries)
