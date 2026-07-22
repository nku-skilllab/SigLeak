"""Small normalization helpers shared across runtime and attack stages."""
from __future__ import annotations

import re
from typing import Any


def safe_identifier(value: str, fallback: str = "item") -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip()) or fallback


def string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    text = str(value).strip()
    return [text] if text else []
