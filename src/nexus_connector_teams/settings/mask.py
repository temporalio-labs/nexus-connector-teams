"""Masking the secret part of a value that is secret only in part. A port of the Go connectors'
settings/mask.go."""

from __future__ import annotations

import re
from urllib.parse import unquote

_BAD_ESCAPE = re.compile(r"%(?![0-9A-Fa-f]{2})")


def mask_url_password(value: str) -> tuple[str, list[str]]:
    """A Variable's mask for a URL that may hold a password, such as a proxy's
    http://user:password@proxy.example:8080: the value with the password replaced by ****, and the
    password as written and, if different, unescaped. A URL without a password is returned as is,
    with no secrets. It finds the password as Go's net/url does, in the part before the last @
    ahead of the first /, ? or #, after the first colon, with or without a scheme, as httpx2 and
    requests read a proxy given as user:password@host:port too."""
    start = 0
    if (i := value.find("://")) >= 0:
        start = i + len("://")
    authority = value[start:]
    if (end := next((i for i, ch in enumerate(authority) if ch in "/?#"), -1)) >= 0:
        authority = authority[:end]
    at = authority.rfind("@")
    if at < 0:
        return value, []
    colon = authority.find(":", 0, at)
    if colon < 0 or colon == at - 1:
        return value, []  # a user without a password, or an empty one
    password = authority[colon + 1 : at]
    secrets = [password]
    # As Go's url.PathUnescape: an invalid escape leaves only the password as written.
    if not _BAD_ESCAPE.search(password) and (unescaped := unquote(password)) != password:
        secrets.append(unescaped)
    return value[: start + colon + 1] + "****" + value[start + at :], secrets
