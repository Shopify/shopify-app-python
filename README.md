# Shopify App Package

Python package for building Shopify applications.

This package encodes the secure, correct way to build a Shopify app. Most of what you need is already handled for you. The guidance below is written so you use the built-in path and do not reimplement (less safely) things the package already does. If you are ever tempted to parse, verify, or refresh something yourself, check the [Common misuses to avoid](#common-misuses-to-avoid) section first.

> **Upgrading from [`ShopifyAPI`](https://github.com/Shopify/shopify_python_api)?** This is a new, framework-agnostic package with a different API, designed for incremental adoption. Adopt it gradually, one route at a time. Breaking changes between releases are listed in the [CHANGELOG](CHANGELOG.md).

## Contents

- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Requirements](#requirements)
  - [Post-quantum TLS and OpenSSL](#post-quantum-tls-and-openssl)
- [Features](#features)
- [Principles](#principles)
- [Start here (the green path)](#start-here-the-green-path)
- [Setup steps](#setup-steps)
- [Using the package](#using-the-package)
  - [Initialization](#initialization)
  - [Converting a request](#converting-a-request)
  - [Converting a Shopify response](#converting-a-shopify-response)
  - [The verify result](#the-verify-result)
  - [Getting the shop](#getting-the-shop)
  - [Verifying requests with exchangeable ID tokens](#verifying-requests-with-exchangeable-id-tokens)
  - [Navigating inside and outside the App Home iframe](#navigating-inside-and-outside-the-app-home-iframe)
  - [GraphQL requests](#graphql-requests)
  - [Optional access scopes](#optional-access-scopes)
  - [Verifying requests without exchangeable ID tokens](#verifying-requests-without-exchangeable-id-tokens)
  - [Getting access tokens with client credentials](#getting-access-tokens-with-client-credentials)
  - [Authenticating client credentials with a client assertion](#authenticating-client-credentials-with-a-client-assertion)
  - [Async variants](#async-variants)
- [Common misuses to avoid](#common-misuses-to-avoid)
- [Contributing, issues, feedback and feature requests](#contributing-issues-feedback-and-feature-requests)

## Prerequisites

Before you start, make sure you have:

- A [Shopify Partner account](https://partners.shopify.com) and a development store
- The [Shopify CLI](https://shopify.dev/docs/api/shopify-cli#installation) installed
- Python 3.8+ and pip
- A web framework project (Django, Flask, or FastAPI)

## Installation

```bash
pip install --upgrade shopifyapp
```

To sign client assertions locally with `create_client_assertion`, install the
optional signing support as well:

```bash
pip install --upgrade "shopifyapp[assertions]"
```

To sign with ML-DSA-65, the post-quantum algorithm, install the
`assertions-pq` extra instead:

```bash
pip install --upgrade "shopifyapp[assertions-pq]"
```

## Requirements

- Python >= 3.8
- For post-quantum TLS to Shopify, Python linked with OpenSSL 3.5 or newer (see [Post-quantum TLS and OpenSSL](#post-quantum-tls-and-openssl))
- httpx for making HTTP requests
- pyjwt for JWT token handling
- The `assertions` extra adds pyjwt's cryptography backend. It is only needed
  for `create_client_assertion`; every other feature works without it.
- ML-DSA-65 client assertions need Python 3.9.2 or later and cryptography 48
  or later, the first release whose wheels sign with ML-DSA-65. The
  `assertions-pq` extra installs it there. The `assertions` extra sets no
  cryptography version. On Python 3.8, sign with RS256.

### Post-quantum TLS and OpenSSL

This package sends HTTPS requests to Shopify with `httpx`, which uses Python's standard `ssl` module and the system TLS library it links. The package does not configure TLS groups by hand, so OpenSSL's defaults apply:

- With OpenSSL 3.5 or newer, the TLS handshake offers the post-quantum hybrid key exchange `X25519MLKEM768`. Shopify's endpoints accept it.
- With an older OpenSSL, the handshake offers only classical key exchange, such as `X25519`. A future quantum computer can decrypt it, including traffic recorded today.

To check which OpenSSL version your Python runtime uses:

```bash
python3 -c 'import ssl; print(ssl.OPENSSL_VERSION)'
```

When Python uses OpenSSL older than 3.5, initializing `ShopifyApp` emits an `OpenSSLVersionWarning` once per process. The package continues to work with the older OpenSSL. To fix it, use a Python linked with OpenSSL 3.5 or newer.

To silence the warning, pass `openssl_version_warning=False` to `ShopifyApp` or filter `shopify_app.OpenSSLVersionWarning` with Python's standard `warnings` module:

```python
import warnings
from shopify_app import OpenSSLVersionWarning, ShopifyApp

# Option 1: silence on initialization
shopify = ShopifyApp(
    client_id=os.getenv("SHOPIFY_API_KEY"),
    client_secret=os.getenv("SHOPIFY_API_SECRET"),
    openssl_version_warning=False,
)

# Option 2: silence with Python's warnings filter
warnings.filterwarnings("ignore", category=OpenSSLVersionWarning)
```

## Features

Each function encodes a piece of the secure green path. Use the listed function rather than building your own version.

Request Verification:

- `verify_admin_ui_ext_req`: Requests from Admin UI extensions
- `verify_app_home_req`: Requests for embedded app home that use App Bridge
- `verify_app_proxy_req`: Requests from storefronts via App Proxy
- `verify_checkout_ui_ext_req`: Requests from checkout UI extensions
- `verify_customer_account_ui_ext_req`: Requests from Customer account UI extensions
- `verify_flow_action_req`: Requests from Flow action extensions
- `verify_pos_ui_ext_req`: Requests from POS UI extensions
- `verify_webhook_req`: Webhook requests

Exchange:

- `exchange_using_token_exchange`: Use Token Exchange to exchange an ID token for an access token
- `exchange_using_client_credentials`: Get access tokens via client credentials, authenticated with the client secret or with a client assertion
- `refresh_token_exchanged_access_token`: Refresh an access token that was created using Token Exchange. Checks if a token refresh can and should happen.

Signing:

- `create_client_assertion`: Create one signed JWT (ML-DSA-65 or RS256) to authenticate a client credentials request. Standalone; needs the `assertions` extra, or the `assertions-pq` extra for ML-DSA-65.

GraphQL:

- `admin_graphql_request`: Make Admin API GraphQL requests with automatic retry handling

Helpers:

- `app_home_patch_id_token`: Securely renders the HTML to refresh a stale ID token. Use this instead of your own logic.
- `app_home_parent_redirect`: Asks the parent (Shopify admin) to redirect to a new URL, breaking out of the iframe
- `app_home_redirect`: Redirects to a relative URL within the app home iframe

## Principles

1. **Built-in best practices:** This package encodes best practices for building Shopify apps as primitives. Use them correctly and you'll build secure, performant apps on the green-path.
2. **What most apps need most of the time:** This package does not intend to focus on some less common features of the Shopify app platform (e.g: Non Embedded apps).
3. **Framework agnostic:** Whether you're using Django, Flask, or FastAPI, this package won't force architectural decisions on you. We provide primitives. You compose them however you wish. We've prototyped extensively to make sure that composition can lead to idiomatic patterns.
4. **Language agnostic:** Whilst this is a Python package, its API is shared with a PHP package. This creates some interesting constraints, and sacrifices some idioms. But... the big benefit is that fixes in one community will benefit the other. As the PHP package evolves, so will the Python package (and vice-versa).

## Start here (the green path)

Most apps follow the same path on every request from Shopify:

1. Convert your framework's request into the package's request shape.
2. Verify the request with the matching `verify_...` function.
3. If `ok` is `False`, return the provided `response`.
4. Use `result.shop` to look up or store the shop's access token.
5. Exchange or refresh the token when needed.
6. Make Admin GraphQL calls, passing the retry response the package gave you.

Every step below has a built-in function. Use it. The recurring rule in this README: if the package already gives you a value or a response, use that value or response. Do not parse, craft, or re-verify it yourself.

## Setup steps

This section will focus on steps that are universal to any web framework. We'll provide examples for Django, FastAPI and Flask. But these examples are fairly universal and can be translated to other approaches.

### Initialize your web framework

- [Django quickstart](https://docs.djangoproject.com/en/stable/intro/tutorial01/)
- [Flask quickstart](https://flask.palletsprojects.com/en/latest/quickstart/)
- [FastAPI quickstart](https://fastapi.tiangolo.com/tutorial/)

### Setup the Shopify CLI

Inside the directory where you initialized your framework create a `shopify.app.toml` (This will be overwritten when you run `shopify app init --reset`):

```toml
client_id = ""
name = ""
application_url = ""
embedded = true

[access_scopes]
scopes = "write_products"

[webhooks]
api_version = "2025-01"
```

Make sure there is at-least a minimal `package.json`:

```json
{
  "name": "my-python-app",
  "scripts": {
    "start": "python manage.py runserver"
  }
}
```

Create a `shopify.web.toml`. The Shopify CLI needs this file to know how to serve your app during development. Set `roles` and the `dev` command so the CLI can serve and proxy your app.

```toml
name = "My Python App"
roles = ["frontend", "backend"]
webhooks_path = "/webhooks/app/uninstalled"

[commands]
dev = "[COMMAND]"
```

Replace `[COMMAND]` with the command to run your app in development mode. For example:

- Django: `python manage.py runserver`
- Flask: `flask run`
- FastAPI: `uvicorn main:app --reload`

### Configure the PORT

The Shopify CLI needs your web framework to run on a specific port. The CLI provides an environment variable. It's important you use this. Here are some examples.

Django (in `manage.py`):

```python
sys.argv.append(f"0.0.0.0:{os.getenv('PORT', '8000')}")
```

Flask (in `app.py`):

```python
app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")))
```

FastAPI (in `main.py`):

```python
uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
```

### Run your app

With these setup steps complete you should be able to run

```bash
shopify app dev --reset
```

Only use the `--reset` flag the first time.

## Using the package

### Initialization

`SHOPIFY_API_KEY` and `SHOPIFY_API_SECRET` are provided by the Shopify CLI.

```python
import os
from shopify_app import ShopifyApp

shopify = ShopifyApp(
    client_id=os.getenv("SHOPIFY_API_KEY"),
    client_secret=os.getenv("SHOPIFY_API_SECRET"),
)
```

For secret rotation, `old_client_secret` is an optional keyword argument. Since the CLI does not provide this env var, you will need to provide it manually. Requests signed with either the current or the old secret are accepted while you roll the secret out, so you avoid downtime during rotation. Read more about [secret rotation](https://shopify.dev/docs/apps/build/authentication-authorization/client-secrets/rotate-revoke-client-credentials).

```python
shopify = ShopifyApp(
    client_id=os.getenv("SHOPIFY_API_KEY"),
    client_secret=os.getenv("SHOPIFY_API_SECRET"),
    old_client_secret=os.getenv("SHOPIFY_OLD_API_SECRET"),
)
```

**Do** set `old_client_secret` while rotating a secret, then remove it once the rotation is complete.

**Do** check `result.log.secret_used` on verified requests to know when the rotation is complete. It is `"old_client_secret"` when a request matched the old secret. Once no request reports it, remove `old_client_secret`.

**Don't** roll a secret without it. If you swap the secret in one step, in-flight requests signed with the previous secret will fail verification.

### Converting a request

So that the package can support multiple frameworks, your app must convert your framework's concept of a Request to the package's concept.

**Do** pass the raw request through unchanged: the method, all headers, the full URL including query string, and the unmodified body.

**Don't** filter headers, drop query parameters, or re-encode the body. Verification depends on the exact bytes Shopify sent. Altering them causes valid requests to fail verification.

Django Example:

```python
# Django passes the request to views and view decorators
def request_to_shopify_req(request):
    return {
        "method": request.method,
        "headers": dict(request.headers),
        "url": request.build_absolute_uri(),
        "body": request.body.decode("utf-8") if request.body else "",
    }
```

FastAPI Example:

```python
from fastapi import Request

async def request_to_shopify_req(request: Request):
    body = await request.body()
    return {
        "method": request.method,
        "headers": dict(request.headers),
        "url": str(request.url),
        "body": body.decode("utf-8") if body else "",
    }
```

Flask Example:

```python
from flask import request

def request_to_shopify_req():
    return {
        "method": request.method,
        "headers": dict(request.headers),
        "url": request.url,
        "body": request.get_data(as_text=True),
    }
```

### Converting a Shopify response

Your app must convert the package's concept of a Response to the framework's concept. The Result provided by the package's function also includes a `log` attribute with these properties:

- `code`: A short string describing the situation
- `detail`: Copy describing the state of the request and what you should do next.
- `req`: The Req that was passed to the function.
- `secret_used`: On a verified request, the secret that matched: `"client_secret"` or `"old_client_secret"`. `None` otherwise.

We recommend logging this information to help you debug.

**Do** return the package's `response` verbatim, including its `status`, `body`, and `headers`.

**Don't** build your own response for failures or drop the headers. The package's response carries the correct status and the security headers Shopify requires (see [Getting the shop](#getting-the-shop) and the App Home section for why this matters).

Django example:

```python
import logging
from django.http import HttpResponse

logger = logging.getLogger(__name__)

def shopify_result_to_response(result):
    logger.info("%s - %s", result.log.code, result.log.detail)

    return HttpResponse(
        result.response.body,
        status=result.response.status,
        headers=result.response.headers,
    )
```

FastAPI example:

```python
import logging
from fastapi.responses import Response

logger = logging.getLogger(__name__)

def shopify_result_to_response(result):
    logger.info("%s - %s", result.log.code, result.log.detail)

    return Response(
        content=result.response.body,
        status_code=result.response.status,
        headers=result.response.headers,
    )
```

Flask Example:

```python
import logging
from flask import Response

logger = logging.getLogger(__name__)

def shopify_result_to_response(result):
    logger.info("%s - %s", result.log.code, result.log.detail)

    return Response(
        response=result.response.body,
        status=result.response.status,
        headers=result.response.headers,
    )
```

### The verify result

Verifying a request returns a result dataclass. Results are similar across all verify functions, with some differences.

Common attributes (all verify functions):

| Attribute | Description | Nullable |
| --- | --- | --- |
| `ok` | Boolean indicating if the request passed verification. Respond with the Response if `False` | No |
| `shop` | The shop sub domain (e.g: `test-shop`, for `test-shop.myshopify.com`). `None` when verification fails. The package parses it according to the request type. Always use this value. See [Getting the shop](#getting-the-shop). | Yes |
| `log` | LogWithReq with `code`, `detail`, `req`, and `secret_used` attributes for debugging and monitoring. | No |
| `response` | Res with `status`, `body`, and `headers` attributes. Return this when `ok` is `False`. Carries required security headers. Return it as-is. | No |

Attributes for Exchangeable ID Token Requests (`verify_app_home_req`, `verify_admin_ui_ext_req`, `verify_pos_ui_ext_req`):

| Attribute | Description | Nullable |
| --- | --- | --- |
| `user_id` | The merchant user ID. `None` if `ok` is `False`. | Yes |
| `id_token` | IdTokenDetails with `exchangeable` (bool), `token` (str), and `claims` (dict) attributes. | Yes |
| `invalid_token_response` | Pre-built response for the invalid token retry flow. Pass it to `exchange_using_token_exchange` and `admin_graphql_request` so Shopify can retry requests with a fresh token. | Yes |

Attributes for App Proxy Requests (`verify_app_proxy_req`):

| Attribute | Description | Nullable |
| --- | --- | --- |
| `logged_in_customer_id` | The customer ID if logged in. `None` if not logged in. This is a customer ID, not a merchant user ID. | Yes |

### Getting the shop

**Do** use `shop` from the verify result. The package returns it only when the request passes verification.

**Don't** read the shop from the request yourself. For example, decoding the ID token without verifying it skips the package's checks.

Webhook and Flow action verification require a JSON object. If you have webhook subscriptions that deliver XML, switch them to JSON before upgrading.

```python
shop = result.shop  # e.g. "test-shop"
```

### Verifying requests with exchangeable ID tokens

Some requests provide exchangeable ID tokens:

1. App home
2. Admin UI Extensions
3. POS UI Extensions

ID tokens from these requests can be exchanged for access tokens, which can be used to access the Admin GraphQL API. These verification methods provide a user id (merchant id) so you can look up an online access token in your database.

#### App Home

First we verify the request:

```python
from .shopify import shopify

def app_home(request):
    req = request_to_shopify_req(request)

    result = shopify.verify_app_home_req(
        req,
        app_home_patch_id_token_path="/auth/patch-id-token",
    )

    # The request should not be trusted
    if not result.ok:
        return shopify_result_to_response(result)
```

`app_home_patch_id_token_path` is required on every `verify_app_home_req` call. It points at your [token-refresh route](#add-the-token-refresh-route). When a page request arrives without a token, or with a stale one, verify redirects the browser there to get a fresh token, so it needs to know the path. Verify checks it on every call, so pass it even on routes that only ever receive `fetch` requests. An empty or missing value returns a configuration error (HTTP 500).

Then we check if there is an access token in the database. If there is one we check if it needs to be refreshed.

```python
    # Your database logic here
    access_token = get_access_token(shop=result.shop, mode="offline")

    if access_token:
        refresh_result = shopify.refresh_token_exchanged_access_token(access_token)

        if not refresh_result.ok:
            return shopify_result_to_response(refresh_result)

        if refresh_result.access_token:
            # Package returned a refreshed token, save it
            save_access_token(refresh_result.access_token)
```

**Do** call `refresh_token_exchanged_access_token` and save the token if one is returned.

**Don't** add your own checks before calling it. It already verifies whether a refresh token exists and whether it has expired, and returns a fresh token only when one is needed. Wrapping it with your own pre-checks just duplicates that logic and risks getting it wrong.

You will need to write the database code to get and save access tokens. The package returns access tokens as dataclasses with these attributes:

| Attribute | Type | Description |
| --- | --- | --- |
| `shop` | str | Shop sub domain (e.g., "test-shop") |
| `access_mode` | str | Access mode: "online" or "offline" |
| `token` | str | The access token |
| `scope` | str | Granted scopes |
| `refresh_token` | str or None | Token used to refresh the access token. `None` for non-expiring tokens. |
| `expires` | str or None | ISO 8601 datetime when access token expires. `None` for non-expiring tokens. |
| `refresh_token_expires` | str or None | ISO 8601 datetime when refresh token expires. `None` for non-expiring tokens. |
| `user` | User or None | User details (online mode only, `None` for offline) |

For the merchant user id, use `result.user_id` from the verify result. Online access tokens also include a `user` object with an `id`; offline tokens have no `user`.

When `access_mode` is "online", the `user` dataclass contains:

| Attribute        | Type | Description                                      |
| ---------------- | ---- | ------------------------------------------------ |
| `id`             | int  | A unique identifier for the user                 |
| `first_name`     | str  | User's first name                                |
| `last_name`      | str  | User's last name                                 |
| `email`          | str  | User's email address                             |
| `email_verified` | bool | Whether the email is verified                    |
| `account_owner`  | bool | Whether the user is the account owner            |
| `locale`         | str  | User's locale (e.g., "en")                       |
| `collaborator`   | bool | Whether the user is a collaborator               |
| `scope`          | str  | User-specific scopes (may differ from app scope) |

Note: For JSON serialization, use `dataclasses.asdict(result.access_token)` to convert to a dictionary.

If there is no access token in the database, use token exchange to get one:

```python
    if not access_token:
        exchange_result = shopify.exchange_using_token_exchange(
            access_mode="offline",
            id_token=result.id_token,
            invalid_token_response=result.invalid_token_response,
        )

        if not exchange_result.ok:
            return shopify_result_to_response(exchange_result)

        # Save the new token
        save_access_token(exchange_result.access_token)
```

Note:

- `exchange_using_token_exchange` receives `result.invalid_token_response` from the verify function. Passing it lets Shopify automatically retry the request if the id token has become stale. Whether you pass it depends on the request type (see the GraphQL section).
- Pass `expiring=False` to request a non-expiring token (no `refresh_token` or `refresh_token_expires`). Defaults to `True`.
- If using online access tokens, use the `user_id` provided by the verify `result`, not the access token.
- If your app has need to access the admin API outside of requests from App Home, Admin UI Extensions or POS UI Extensions you should also exchange and save an offline token.

##### Return the required App Home response headers

App home requests require [special Response headers](https://shopify.dev/docs/apps/build/security/set-up-iframe-protection) (for example, the `Content-Security-Policy` `frame-ancestors` directive). These headers are what allow your app to load securely inside the Shopify admin iframe.

**Do** copy the headers from the verify result onto your App Home response:

```python
# Copy headers from result to your response
for header, value in result.response.headers.items():
    response[header] = value
```

When `ok` is `False`, return the provided `response` as-is. When `ok` is `True`, copy `response.headers` onto your framework's response before rendering App Home.

App requests should also contain [App Bridge](https://shopify.dev/docs/api/app-bridge) and [Polaris Web Components](https://shopify.dev/docs/api/app-home/using-polaris-components) script tags so they remain secure and can look like Shopify:

```html
<script
  src="https://cdn.shopify.com/shopifycloud/app-bridge.js"
  data-api-key="{{ client_id }}"
></script>
<script src="https://cdn.shopify.com/shopifycloud/polaris.js"></script>
```

Replace `{{ client_id }}` with the `SHOPIFY_API_KEY` provided by the Shopify CLI.

##### Add the token-refresh route

Add a route that serves the token-refresh (patch ID token) page. This is what makes ordinary link and full-page navigation inside the App Home iframe work: when a navigation reaches your server without a session token, App Bridge uses this route to obtain a fresh one and retry the original request. Skipping it means in-app navigations that arrive without a token cannot recover.

**Do** use `app_home_patch_id_token` for this route:

```python
def patch_id_token(request):
    req = request_to_shopify_req(request)
    result = shopify.app_home_patch_id_token(req)

    return shopify_result_to_response(result)
```

**Don't** build your own token-refresh page. By using `app_home_patch_id_token`, your app stays secure against known attack vulnerabilities.

This route should match the path configured in `verify_app_home_req`:

```python
    result = shopify.verify_app_home_req(
        req,
        app_home_patch_id_token_path="/auth/patch-id-token",
    )
```

#### Admin UI Extensions

Admin UI Extension are very similar to App Home. You only need change the verify method:

```python
result = shopify.verify_admin_ui_ext_req(req)
```

Admin UI extensions do not need the app home patch id token route. They do not need special headers or Polaris and App Bridge.

#### POS UI Extension

POS UI Extension are very similar to App Home. You only need change the verify method:

```python
result = shopify.verify_pos_ui_ext_req(req)
```

POS UI extensions do not need the app home patch id token route. They do not need special headers or Polaris and App Bridge.

### Navigating inside and outside the App Home iframe

App Home renders inside a cross-origin iframe. Because of this, ordinary links and redirects need care: the iframe cannot rely on cookies, and every authenticated request needs a session token. Use the helpers below rather than building redirects by hand.

The redirect helpers, `app_home_parent_redirect` and `app_home_redirect`, do not verify the request. In their result, `ok` is `True` when the redirect response was built, and `shop` is the value you passed in. Neither one tells you who sent the request.

**Do** call `verify_app_home_req` first, and pass `shop` from its result to the redirect helper.

**Don't** pass a shop that you read from the URL or the request body, and don't use the redirect helper's `ok` or `shop` to decide which shop a request is for.

#### Redirecting outside the App Home iframe

Use `app_home_parent_redirect` when you need to redirect the merchant to an external URL, breaking out of the app iframe:

```python
def some_handler(request):
    req = request_to_shopify_req(request)

    result = shopify.verify_app_home_req(req, app_home_patch_id_token_path="/auth/patch-id-token")
    if not result.ok:
        return shopify_result_to_response(result)

    # Redirect to an external URL
    redirect_result = shopify.app_home_parent_redirect(
        req,
        redirect_url="https://example.com",
        shop=result.shop,
    )

    return shopify_result_to_response(redirect_result)
```

For navigating to admin pages, we recommend using [Admin Intents](https://shopify.dev/docs/apps/build/admin/admin-intents) as this provides the best merchant experience. However, if this is not possible, you can redirect to Shopify admin pages using the `shop` value from the verify result (e.g., `f"https://admin.shopify.com/store/{result.shop}/products"`).

#### Redirecting within the App Home iframe

Use `app_home_redirect` when you need to redirect to another route within your app, staying inside the app iframe:

```python
def some_handler(request):
    req = request_to_shopify_req(request)

    result = shopify.verify_app_home_req(req, app_home_patch_id_token_path="/auth/patch-id-token")
    if not result.ok:
        return shopify_result_to_response(result)

    # Redirect to another route within the app
    redirect_result = shopify.app_home_redirect(
        req,
        redirect_url="/dashboard",
        shop=result.shop,
    )

    return shopify_result_to_response(redirect_result)
```

Note: The redirect URL must be a relative path starting with `/`. URL parameters from the original request are automatically merged into the redirect URL.

#### Authenticated navigation between your own pages

App Bridge attaches the session token to `fetch` and `XMLHttpRequest`, and it intercepts link clicks on `a`, `s-link`, `s-button`, and `s-clickable` elements. It does not intercept same-origin navigations that target the current frame, so an ordinary link or full-page navigation to one of your own pages reaches your server without a session token, and the destination cannot verify the request.

You do not need a single-page app to handle this. As long as you wire the [token-refresh route](#add-the-token-refresh-route) and pass `app_home_patch_id_token_path` to every `verify_app_home_req` call, the package recovers automatically: when a navigation arrives without a token, verify returns a response that redirects to the patch ID token page, App Bridge re-requests the same URL with a fresh token, and the retried request verifies. Standard multi-page apps work this way.

Do not pass the ID token as a URL parameter to work around this. The token expires after about a minute, so it goes stale on any later navigation, and tokens in URLs leak into logs, referrers, and browser history.

For more detail, see the [App Home documentation](https://shopify.dev/docs/api/app-home).

### GraphQL requests

The package provides a method for making Admin GraphQL requests. Note, there may be a better more performant way to access data using Shopify's infrastructure rather than your own:

- App Home has [Direct API](https://shopify.dev/docs/api/app-home#direct-api-access).
- Admin UI Extensions have [the Query API](https://shopify.dev/docs/api/admin-extensions/latest/api/target-apis/standard-api#standardapi-propertydetail-query)
- POS UI Extensions have [Direct API](https://shopify.dev/docs/api/pos-ui-extensions/latest#direct-api-access)
- Customer Account UI Extensions can query [the Customer Account API](https://shopify.dev/docs/api/customer-account-ui-extensions/latest/apis/customer-account-api), the [Storefront API](https://shopify.dev/docs/api/customer-account-ui-extensions/latest/apis/storefront-api) and the [Order Status API](https://shopify.dev/docs/api/customer-account-ui-extensions/latest/apis/order-status-api/addresses).
- Checkout UI Extensions can query the [Storefront API](https://shopify.dev/docs/api/checkout-ui-extensions/latest/apis/storefront-api) directly.

**Do** prefer the surface-specific data APIs above when you can. **Don't** route data through your own server with `admin_graphql_request` when a faster first-party option exists for that surface.

If you do wish to access the Admin GraphQL API on your server, here is how:

#### When responding to a request from Shopify

Here is how to make a GraphQL request in the context of a request from Shopify. Important notes about this example:

1. This example will use an app home request, but it applies to multiple verify methods
2. This example assumes the request is idempotent
3. This example assumes, that in the event of a failure, you just want Shopify to retry the request.

More details on points 2 & 3 after the code example.

```python
def app_home_handler(request):
    req = request_to_shopify_req(request)

    result = shopify.verify_app_home_req(req, app_home_patch_id_token_path="/auth/patch-id-token")
    if not result.ok:
        return shopify_result_to_response(result)

    # Your database logic here
    access_token = get_access_token(shop=result.shop, mode="offline")

    # If there is no stored token (for example after a delete & retry, where the token
    # was just deleted), exchange one before using it. Otherwise `access_token` is None
    # and the request below crashes.
    if not access_token:
        exchange_result = shopify.exchange_using_token_exchange(
            access_mode="offline",
            id_token=result.id_token,
            invalid_token_response=result.invalid_token_response,
        )
        if not exchange_result.ok:
            return shopify_result_to_response(exchange_result)
        save_access_token(exchange_result.access_token)
        access_token = exchange_result.access_token

    graphql_result = shopify.admin_graphql_request(
        """
        {
            shop {
                id
            }
        }
        """,
        shop=result.shop,
        access_token=access_token.token,
        api_version="2025-01",
        # Passing `result.invalid_token_response` from the verify function
        # tells `admin_graphql_request` in what context the GraphQL request is being made.
        # This becomes important if the GraphQL request fails and you wish for Shopify to retry the request.
        invalid_token_response=result.invalid_token_response,
    )

    # The GraphQL failed
    if not graphql_result.ok:

        # The access_token is invalid
        # In this example we take the simplest possible approach
        # But depending on your logic, you may want a more complex approach
        # Options are detailed below
        if graphql_result.log.code == "unauthorized":
            delete_access_token(shop=result.shop, mode="offline")

        return shopify_result_to_response(graphql_result)

    shop_id = graphql_result.data["shop"]["id"]
```

**Do** branch on the `log` `code` the package returns, as shown above.

**Don't** invent your own error codes or parse error messages. Branch on the `log` `code` the package returns.

Some failures are unrecoverable (for example the app was uninstalled), in which case the merchant must reinstall. If the token is valid but the merchant has not approved a required scope, they must approve it (do not retry). If the token is revoked or invalid, you can recover; the options are below.

For a revoked or invalid token, there are different approaches you can take:

| Option | Steps | Use when |
| --- | --- | --- |
| 1. Delete & retry (shown above) | Delete token, return retry response | Request is idempotent. OK for Shopify to auto-retry |
| 2. Exchange & update with retry fallback | Token exchange, update token, retry GraphQL, (on fail) delete token, return retry response | Request is not idempotent. You can revert prior operations. OK for Shopify to auto-retry |
| 3. Exchange with no fallback | Token exchange, update token, retry GraphQL, (on fail) delete token, return non-retry 401 response | Request is not idempotent. It is not OK for Shopify to auto-retry |

**Note on "Delete & retry":** after you delete the token and return the retry response, App Bridge retries the _same_ request with a fresh session token. That retried request no longer has a stored access token, so the route it lands on must be able to obtain one again (exchange `id_token` from the verify result). If the route only reads a stored token, the retry will fail. The App Home flow above already handles this: it exchanges a token when none is stored.

#### In a background job

When making GraphQL requests in a background job (e.g., processing a webhook, scheduled task) pass `None` for `invalid_token_response`. If the access token is invalid, the request will simply fail.

**Do** pass `None` here. In a background job there is no live request for Shopify to retry, so there is nothing for a retry response to attach to.

```python
def process_job(shop):
    # Your database logic here
    access_token = get_access_token(shop=shop, mode="offline")

    graphql_result = shopify.admin_graphql_request(
        """
        {
            shop {
                id
            }
        }
        """,
        shop=shop,
        access_token=access_token.token,
        api_version="2025-01",
        invalid_token_response=None,
    )

    if not graphql_result.ok:
        return

    shop_id = graphql_result.data["shop"]["id"]
```

#### Customizing GraphQL Requests

`admin_graphql_request` has the following options to customize the GraphQL Request:

- `shop`: Shop domain (e.g., "test-shop").
- `access_token`: Valid access token for the shop.
- `api_version`: API version (e.g., "2025-01")
- `variables`: Optional dictionary of GraphQL variables to pass with your query
- `headers`: Optional dictionary of additional HTTP headers to include in the request
- `max_retries`: Optional custom retry count for rate-limited or transient errors (default: 2)
- `invalid_token_response`: From verification result. If provided, enables retry response when token is invalid (Admin UI Extension or App Home with idempotent operation). If `None`, only fail response is available (requests without ID tokens, background jobs, requires user input before retry)

#### The GraphQL Result

`admin_graphql_request` returns a result dataclass with these attributes:

- `ok`: Boolean indicating if the request was successful.
- `shop`: The shop domain, or `None` if the request failed.
- `log`: Log with `code` and `detail` attributes describing the result state.
- `response`: Res with `status`, `body`, and `headers` attributes.
- `http_logs`: List of HttpLog dataclasses for debugging and monitoring.
- `data`: The GraphQL response data (dict), or `None` if the request failed.
- `extensions`: The GraphQL extensions (dict, e.g., cost information), or `None` if not present.

### Optional access scopes

Use [`admin_graphql_request`](#graphql-requests) on your server to query granted scopes or revoke optional scopes. Check the revoke mutation's `userErrors` even when the package result is `ok`.

To request merchant approval, use App Bridge in embedded apps or Shopify's approval redirect in standalone apps.

See [Manage access scopes](https://shopify.dev/docs/apps/build/authentication-authorization/manage-access-scopes) for configuration, deployment, examples, and grant rules.

### Verifying requests without exchangeable ID tokens

The following requests do not provide the required information for token exchange:

- Webhooks
- App Proxy
- Customer Account UI Extension
- Checkout UI Extension

Webhook and App Proxy requests do not provide an id token. Customer Account and Checkout UI Extensions provide an id token, but it is not exchangeable. None of these requests provide a merchant user ID.

If you require access to the Shopify Admin GraphQL API during these requests you must load an offline access token that was exchanged from an App Home, Admin UI or POS UI Extension request.

In every case below, use `result.shop` to look up the stored token. Do not parse the shop yourself (see [Getting the shop](#getting-the-shop)).

#### Webhooks

```python
def webhook_handler(request):
    req = request_to_shopify_req(request)

    result = shopify.verify_webhook_req(req)
    if not result.ok:
        return shopify_result_to_response(result)

    # Your database logic here
    access_token = get_access_token(shop=result.shop, mode="offline")
```

#### App Proxy

App proxy is very similar to webhooks:

```python
result = shopify.verify_app_proxy_req(req)
logged_in_customer_id = result.logged_in_customer_id
```

If the customer is not logged in, the `logged_in_customer_id` will be `None`. Do not confuse this with a `user_id` stored with an online token, which are merchant IDs, not customer IDs.

#### Customer Account UI Extension

Customer Account UI Extensions are almost identical to webhooks:

```python
result = shopify.verify_customer_account_ui_ext_req(req)
```

#### Checkout UI Extension

Checkout UI Extensions are almost identical to webhooks:

```python
result = shopify.verify_checkout_ui_ext_req(req)
```

#### Flow actions

Flow Action requests are almost identical to webhooks:

```python
result = shopify.verify_flow_action_req(req)
```

### Getting access tokens with client credentials

[Client credentials exchange](https://shopify.dev/docs/apps/build/authentication-authorization/access-tokens/client-credentials-grant) allows you to obtain an access token using only your app's client ID and client secret, without requiring an ID token. This is designed for trusted, server-to-server integrations (for example, internal automation or back-office services).

**Do** use this for trusted server-to-server work where there is no merchant request.

**Don't** use it to authenticate a request coming from App Home or an extension. Those requests carry an ID token, and you should verify them and exchange that token instead.

```python
def get_or_refresh_access_token(shop):
    # Check if we have a valid token
    existing_token = get_access_token(shop)
    if existing_token and not is_expired(existing_token.expires):
        return existing_token

    # Get a new token using client credentials
    result = shopify.exchange_using_client_credentials(shop=shop)

    if not result.ok:
        # Log the error
        logger.error(f"{result.log.code} - {result.log.detail}")
        return None

    # Save the new token
    save_access_token(result.access_token)
    return result.access_token
```

The `access_token` dataclass contains:

| Attribute     | Description                                         |
| ------------- | --------------------------------------------------- |
| `shop`        | The shop sub domain (e.g., "test-shop")             |
| `access_mode` | Always "offline"                                    |
| `token`       | The access token string                             |
| `scope`       | The granted scopes                                  |
| `expires`     | ISO 8601 expiry calculated from the endpoint response |
| `user`        | Always `None` for client credentials                |

Note: Client credentials tokens do not include a refresh token. Read `expires`
to know when the token expires, and request a new one with
`exchange_using_client_credentials` when it does.

These methods do not follow redirects with either authentication method, even
if an injected client enables them. A 307/308 can forward the credential-bearing
POST body. Redirects return a failed result using the existing error-code rules,
with the original status in the HTTP log. The per-request setting leaves the
client configuration and other operations unchanged.

> **Upgrade note.** Client-secret requests now override redirect-enabled client
> defaults. Check the shop and intended endpoint instead of relying on a redirect.

### Authenticating client credentials with a client assertion

Instead of the client secret, one client credentials call can authenticate with
a client assertion: a short-lived JWT your app signs with a private key whose
public key is registered with Shopify. Assertion authentication needs an active
registered public key and an app installation on the target shop. To create a key pair and register its public key, see
[Get application-only access tokens](https://shopify.dev/docs/apps/build/authentication-authorization/application-only-access-tokens).

`client_assertion` is a keyword argument of each call, not app configuration.
Omit it, or pass `None`, to keep client-secret authentication. The app
constructor is unchanged, and the package never signs an assertion for you.
Keep the real client secret in the existing app configuration.

Supply an already-loaded native private key to `create_client_assertion`, then
pass the returned string to one exchange call:

```python
from shopify_app.assertions import create_client_assertion

assertion = create_client_assertion(
    shop="shop-name",
    client_id=client_id,
    kid="the-registered-key-id",
    private_key=private_key,
    lifetime_seconds=60,  # optional: default 60, maximum 300
)

result = shopify.exchange_using_client_credentials(
    shop="shop-name", client_assertion=assertion
)
```

`create_client_assertion` is standalone: it needs no `ShopifyApp` instance,
client secret, ID token or network access. It accepts only an already-loaded
native private key, and it selects the algorithm from the key:

| Key | Algorithm | Use it for |
| --- | --- | --- |
| `mldsa.MLDSA65PrivateKey` | `ML-DSA-65` | New keys. Post-quantum. Needs Python 3.9.2 or later. |
| `rsa.RSAPrivateKey`, 3072 bits or more | `RS256` | New keys, when your runtime cannot sign with ML-DSA-65. |
| `rsa.RSAPrivateKey`, 2048 bits or more | `RS256` | Only keys that you registered before Shopify required 3072 bits. |
| `ec.EllipticCurvePrivateKey` on P-256 | `ES256` | Only keys that you already registered. Do not register a new EC key. |

ML-DSA-44 and ML-DSA-87 keys, other curves, PEM strings, JWKs, file paths,
passphrases, shared secrets, public keys and signer callbacks are rejected.
Invalid input raises `ClientAssertionArgumentError`, a missing `assertions`
extra raises `ClientAssertionSigningUnavailableError`, and a crypto-library
failure raises `ClientAssertionSigningError`. No failure makes an HTTP
request, and no failure signs with another algorithm.

To make an ML-DSA-65 key, and the public key that you register for it as a
JWK with a `kid` (install the `assertions-pq` extra first):

```python
import base64
import json

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import mldsa

private_key = mldsa.MLDSA65PrivateKey.generate()
pem = private_key.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
)  # Store this in your secret manager, never in code or logs.

public_jwk = {
    "kty": "AKP",
    "alg": "ML-DSA-65",
    "kid": "the-registered-key-id",
    "pub": base64.urlsafe_b64encode(private_key.public_key().public_bytes_raw())
    .rstrip(b"=")
    .decode("ascii"),
}
print(json.dumps(public_jwk))  # Register this public key for the app.
```

Signing with `ES256` or with an RSA key shorter than 3072 bits (2048 to 3071
bits) is deprecated: Shopify blocks registering new keys of those kinds, while
existing registered keys keep working. `create_client_assertion` continues to
return a valid signed JWT for them and emits
`shopify_app.assertions.ClientAssertionDeprecationWarning` (a `UserWarning`
subclass) once per process per deprecated key kind, pointing you to rotate to
`ML-DSA-65` or an RSA key of at least 3072 bits. `ML-DSA-65` keys and RSA keys
of 3072 bits or more emit no warning.

To silence the warning while you plan a key rotation, filter
`ClientAssertionDeprecationWarning` with Python's standard `warnings` module:

```python
import warnings
from shopify_app.assertions import ClientAssertionDeprecationWarning

warnings.filterwarnings("ignore", category=ClientAssertionDeprecationWarning)
```

Or filter by message prefix with `PYTHONWARNINGS` (Python evaluates
`PYTHONWARNINGS` at startup before third-party modules such as
`shopify_app.assertions` can be imported, so passing the class path prints
`Invalid -W option ignored`):

```bash
PYTHONWARNINGS="ignore:Signing Shopify client assertions"
```

Load the key once, for example with `cryptography`'s
`serialization.load_pem_private_key`, and pass the key object, never the key
text. The package rejects key text without echoing it, but an error reporter
that records local variables (Sentry's Python SDK does by default) can still
capture text passed by mistake.

An assertion authenticates only once:

- Create a fresh assertion for every attempt, including after a timeout, a 503
  or any other failure, and even while the previous assertion is still inside
  its lifetime.
- An assertion request makes one HTTP attempt and never falls back to the
  client secret. Redirects are not followed on either authentication path.
- The request must carry no other credential. If an injected HTTP client is
  configured with an `Authorization` or `X-Shopify-Access-Token` header, the
  call returns a `configuration_error` result before sending anything.
- An injected client must be an inspectable `httpx.Client` or `AsyncClient`
  without default query parameters. The package does not change client defaults.
  Custom hooks and transports must honor the per-request authentication and
  redirect controls and must not add retries.
- The logged request body shows `client_assertion` as `[REDACTED]`.

If you sign with a remote signer or a KMS, skip `create_client_assertion` and
pass your own completed assertion to `client_assertion`.

### Async variants

Every network call has an async version with the same signature and an `_async` suffix: `exchange_using_token_exchange_async`, `refresh_token_exchanged_access_token_async`, `exchange_using_client_credentials_async`, and `admin_graphql_request_async`. Use these in async frameworks (for example FastAPI) so you do not block the event loop.

## Common misuses to avoid

The package already handles these for you. Rebuilding them yourself is slower, and in the security-sensitive cases it is genuinely risky. Use the built-in path.

| Don't | Do instead | Why |
| --- | --- | --- |
| Parse the shop from the ID token or request | Use `result.shop` | The package parses it according to the request type. Use it to look up the store’s access token. |
| Build your own token-refresh page | Use `app_home_patch_id_token` | It returns a complete, safe response. Custom pages that render request values are a common injection risk. |
| Render App Home without the response headers | Copy `result.response.headers` onto your response | These are the required iframe-protection headers (for example CSP `frame-ancestors`). |
| Craft your own response on a failed verify | Return `result.response` as-is | It has the correct status and the security headers already set. |
| Alter headers, query string, or body before verifying | Pass the raw request through unchanged | Verification depends on the exact bytes Shopify sent. |
| Add the ID token to the URL, or reach for a single-page app, to keep navigation authenticated | Wire the token-refresh route and pass `app_home_patch_id_token_path` on every verify | Same-origin link and full-page navigations arrive without a session token. The route lets App Bridge re-request with a fresh one, so multi-page apps work without tokens in URLs. |

## Contributing, issues, feedback and feature requests

This package does not accept contributions, but we'd love to hear your feedback.

To report a bug, request a feature, or share feedback, [post in the Shopify dev community forums](https://community.shopify.dev/new-topic?title=[Feedback%20for%20python%20package]&category=shopify-cli-libraries&tags=python-library&domain=Python%20Library). Please don’t open pull requests or GitHub issues here; They will be closed automatically.

We triage and discuss work in the forums. Please see [CONTRIBUTING.md](https://github.com/Shopify/shopify-app-python?tab=contributing-ov-file) for details.

## Created a template?

We've confirmed that AI can scaffold an app using this README. If you create an app template and you'd like to open source it, we'd love to hear from you. Perhaps it can benefit other Python developers.
