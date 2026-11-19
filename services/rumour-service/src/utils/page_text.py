"""Turn a downloaded page into text."""

from __future__ import annotations

import re

_CHARSET = re.compile(r"charset=[\"']?([\w.-]+)", re.IGNORECASE)


def decode_page(raw: bytes, content_type: str | None) -> str:
    """
    Decode with the charset the server declared, else UTF-8.

    `requests` reports ISO-8859-1 for any text/html page without a charset, which
    turns Bangla pages into unreadable symbols, so its guess is not used.
    """
    declared = _CHARSET.search(content_type or "")
    try:
        return bytes(raw).decode(declared.group(1) if declared else "utf-8", errors="replace")
    except LookupError:
        return bytes(raw).decode("utf-8", errors="replace")
