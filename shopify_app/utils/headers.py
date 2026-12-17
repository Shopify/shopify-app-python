"""Header normalization utilities."""

from __future__ import annotations

from typing import Dict, List, Mapping


def _normalize_headers(headers: Mapping[str, object]) -> Dict[str, object]:
    """
    Normalize HTTP headers for case-insensitive lookup of exactly one value.

    HTTP headers are case-insensitive per RFC 2616, but different frameworks
    and clients may send them with different casing. This function normalizes
    all header names to lowercase to ensure consistent access.

    Frameworks give each header value as a string, or as a list of strings. A
    header with exactly one string value maps to that string. Every other
    header maps to a value that is not a string: a list with several values,
    an empty list, a value that is not a string, or a name that is present more
    than once with different casing. Callers must treat a value that is not a
    string as an invalid header value, and must never use one of its values.

    Args:
        headers (dict): Dictionary of HTTP headers

    Returns:
        dict: Dictionary with lowercase header names, each mapped to its string
        value, or to a non-string value when the header value is invalid
    """
    values_by_name: Dict[str, List[object]] = {}
    for name, value in headers.items():
        values_by_name.setdefault(_header_name(name), []).append(value)

    return {
        name: _single_value(values[0]) if len(values) == 1 else values
        for name, values in values_by_name.items()
    }


def _header_name(name: object) -> str:
    """Return a header name as lower-case text. A framework can give it as bytes."""
    if isinstance(name, (bytes, bytearray)):
        return name.decode("latin-1").lower()
    return str(name).lower()


def _single_value(value: object) -> object:
    """Unwrap a list that contains exactly one string. Return other values as they are."""
    if isinstance(value, list) and len(value) == 1 and isinstance(value[0], str):
        return value[0]
    return value
