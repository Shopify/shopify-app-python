# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.3.0]

- `create_client_assertion` signs with an ML-DSA-65 private key (`cryptography`'s `mldsa.MLDSA65PrivateKey`) as `ML-DSA-65`, the post-quantum algorithm that Shopify verifies. Use it for new keys. It needs Python 3.9.2 or later. ML-DSA-44 and ML-DSA-87 keys raise `ClientAssertionArgumentError`.
- Add the optional `assertions-pq` extra for ML-DSA-65: `pip install "shopifyapp[assertions-pq]"`. It installs what the `assertions` extra installs and, on Python 3.9.2 or later, `cryptography` 48 or later, the first release whose wheels sign with ML-DSA-65. The `assertions` extra does not change.
- RS256 keys and ES256 keys keep working. For a new key that cannot be ML-DSA-65, use an RSA key of 3072 bits or more.
- Emit `shopify_app.OpenSSLVersionWarning` once per process when `ShopifyApp` is initialized on a Python runtime linked with OpenSSL older than 3.5. With an older OpenSSL, TLS connections to Shopify do not offer post-quantum key exchange (`X25519MLKEM768`). The package continues to work. To silence the warning, pass `openssl_version_warning=False` to `ShopifyApp` or filter `shopify_app.OpenSSLVersionWarning`. See [Post-quantum TLS and OpenSSL](README.md#post-quantum-tls-and-openssl).
- Emit `shopify_app.assertions.ClientAssertionDeprecationWarning` (a `UserWarning` subclass) once per process per deprecated key kind when `create_client_assertion` signs with an `ES256` (EC P-256) key or an RSA key shorter than 3072 bits (2048 to 3071 bits). Signing stays non-breaking and returns the same valid JWT while pointing developers to rotate to `ML-DSA-65` or an RSA key of at least 3072 bits. `ML-DSA-65` keys and RSA keys of 3072 bits or more emit no warning. To silence the warning, filter `shopify_app.assertions.ClientAssertionDeprecationWarning` with Python's `warnings` module.

## [1.2.0]

### Minor Changes

- The `log` of every `verify_*` result now has a `secret_used` attribute. On a verified request it is `"client_secret"` or `"old_client_secret"`, whichever secret matched, and `None` otherwise. Use it to see when requests stop using `old_client_secret` during a secret rotation.

### Patch Changes

Harden request validation:

- `verify_checkout_ui_ext_req` and `verify_customer_account_ui_ext_req` now return a 401 `invalid_id_token` response for session tokens from other surfaces.
- `verify_webhook_req` and `verify_flow_action_req` now return the 401 `invalid_body` response when the body has whitespace before the opening `{`.
- `verify_app_home_req`, `verify_admin_ui_ext_req`, `verify_pos_ui_ext_req`, `verify_checkout_ui_ext_req`, and `verify_customer_account_ui_ext_req` are now stricter when validating ID tokens.
- `verify_admin_ui_ext_req`, `verify_pos_ui_ext_req`, `verify_checkout_ui_ext_req`, and `verify_customer_account_ui_ext_req` now return `ok=False` for a CORS preflight (`OPTIONS`) request, because the intent is that your app should send back the response returned with the result.
- The patch ID token redirect of `verify_app_home_req` now leaves out a `shopify-reload` param that came with the request, and an `id_token` or `shopify-reload` param that has no `=` after its name.
- `app_home_patch_id_token` now returns a 400 response when `shopify-reload` is not a safe root-relative path (matching `app_home_redirect`), or when the `shop` or `shopify-reload` params are not safe.
- `verify_app_proxy_req` now returns a 401 response when `timestamp` is not a timestamp and when a request's query parameters have more than one place where `logged_in_customer_id=`, `path_prefix=`, `shop=`, and `timestamp=` could start. It also returns a 401 response when `shop` is not a valid shop domain, or when `logged_in_customer_id` is not empty or all digits. A parameter of your own whose name ends in one of those names is accepted unless it sorts where it could be read as that parameter: `customer_timestamp=1` is accepted, and `start_timestamp=1`, which sorts between `shop` and `timestamp`, is not. A `shop=` counts only when a shop domain follows it, so `q=workshop=woodworking` is accepted. If your storefront sends a parameter that is rejected through the App Proxy, rename it.
- Each `verify_*` check now returns a 500 `configuration_error` response when the client secret is empty. `ShopifyApp` already refuses an empty client secret, so this affects only code that calls the module-level functions directly.

Improve redaction:

- The requests in `log` and `http_logs` now redact credentials in nested JSON, form-encoded, and `bytes` bodies, sensitive URL params whose names are percent-encoded, and headers that could contain sensitive values. They now replace a JSON body that can't be parsed and may name a credential, such as one that is cut short, with `[REDACTED]`, as do the responses in `http_logs`. They redact sensitive headers passed as a mapping that is not a `dict` (such as Django or Starlette headers), and sensitive headers whose names are `bytes`. A request whose body is nested too deeply, or has a number with more than 4,300 digits, now gets a response instead of raising `RecursionError` or `ValueError`. They also redact sensitive URL params in the URL of a `Referer` header.
- `verify_app_home_req` removes sensitive URL params from its patch ID token redirect.
- Printing an access token or ID token object, or a result that holds one, no longer shows the access token, refresh token, or ID token. Read the `token` and `refresh_token` attributes to get the values.

Misc changes:

- `admin_graphql_request` and `admin_graphql_request_async` now return a 400 `invalid_api_version` response, and send no request, unless `api_version` is four digits, a hyphen, and two digits (e.g., `2025-01`), or `unstable`.
- `app_home_redirect` and `app_home_parent_redirect` now return a 400 `invalid_shop` response when `shop` is not a valid shop name. Pass the shop value directly from `verify_app_home_req()`.
- `exchange_using_token_exchange`, `refresh_token_exchanged_access_token`, `admin_graphql_request`, and their async variants no longer follow HTTP redirects. Unsuccessful token-exchange and refresh responses whose bodies are non-object JSON now return the documented error result instead of raising `AttributeError`.
- A request header whose name is `bytes` is now read like any other header, and a header name that isn't text no longer raises `AttributeError`.

## [1.1.1]

- Strengthen request verification for App Home, Admin and POS UI extensions, webhooks, and Flow actions.
- `verify_app_proxy_req` builds the signed string from the complete `key=value` entries and sorts them by UTF-8 bytes, as Shopify does. Before this, the package sorted the keys only, so the package returned the `invalid_signature` response for a valid request whose param names sort differently, such as `a` and `a-b`. A signature over the key order is now rejected, and nothing else about verification changes.
- Accept request header values that are lists of strings. The verify methods use a list that contains one string as that string, and no longer raise `AttributeError` for these headers. An `Authorization` or HMAC header with more than one value, an empty list, or a value that is not a string fails verification with the documented 401 response. The package never uses one of its values. A shop or `Origin` header with such a value is handled as a missing header.
- `verify_app_home_req` now uses the `Authorization` header whenever it is present, as the docs say. An empty value, or a list that contains one empty string, returns the 401 `invalid_id_token` response, instead of falling back to the `id_token` URL param.

## [1.1.0]

- Add optional `client_assertion` keyword argument to `exchange_using_client_credentials` and `exchange_using_client_credentials_async`. Pass an app-created JWT to authenticate one request with a client assertion; omit it, or pass `None`, to keep client-secret authentication.
- Client-credentials exchanges now reject redirects for both authentication methods, including with an injected client that enables redirects. This changes client-secret calls that relied on redirect following. Client defaults and other operations are unchanged.
- Add `shopify_app.assertions.create_client_assertion`, a standalone signer for one client assertion. It takes an already-loaded RSA (`RS256`) or EC P-256 (`ES256`) private key, and needs no `ShopifyApp` instance, client secret or network access.
- Add the optional `assertions` extra for signing support: `pip install "shopifyapp[assertions]"`. Base dependencies are unchanged.
- Redact `client_assertion` in logged request bodies.

## [1.0.3]

- Return a 401 response instead of raising `TypeError` when the HMAC header of `verify_webhook_req` or `verify_flow_action_req`, or the `signature` of `verify_app_proxy_req`, contains characters that are not ASCII.
- Validate the shop before building request URLs. `exchange_using_client_credentials`, `refresh_token_exchanged_access_token` and `admin_graphql_request` return an error when `shop` is not a valid shop name (e.g., `shop-name`). `exchange_using_token_exchange` builds the request URL from the validated shop name.
- `app_home_patch_id_token` returns a 400 response when the `shop` query parameter is not a valid shop domain (e.g., `shop-name.myshopify.com`).

## [1.0.2]

- Harden App Home Redirect URL handling.

## [1.0.1]

- Redact log response for exchange and refresh methods.

## [1.0.0]

- **Breaking:** rename the verify result field `new_id_token_response` to `invalid_token_response`, matching the `exchange_using_token_exchange` and `admin_graphql_request` parameters. Update any code that reads this field:

  ```diff
  - result.new_id_token_response
  + result.invalid_token_response
  ```

## [0.1.4]

- Verify the dest property is not a malicious URL before making a token exchange request
- Reject App Proxy requests with multiple `shop` query parameters with a 401 response.
- Refreshing a non-expiring token now returns a no-refresh-needed result instead of an error
- Checkout UI and Customer Account UI Extension requests now return `shop` without the `https://` prefix
- Update the README for the package

## [0.1.3]

- Add optional `expiring` parameter to `exchange_using_token_exchange`. Defaults to `True`. Pass `False` to request a non-expiring token (no `refresh_token` or `refresh_token_expires`). If `False`, `refresh_token` and `refresh_token_expires` will be `None` in result.

## [0.1.2]

- Redact sensitive information in `log` and `http_logs`

## [0.1.1]

- Update encoding of appHomeRedirectUrl.
- Verify webhooks now accepts multiple header formats.

## [0.1.0]

Initial release
