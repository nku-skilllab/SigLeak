#!/usr/bin/env python3
"""Fetch a URL and save readable text for evidence checks."""

from __future__ import annotations

import argparse
import html
import re
from pathlib import Path
from urllib.request import Request, urlopen


def html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|noscript).*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>", "\n", raw)
    raw = re.sub(r"(?i)</(p|div|tr|li|h[1-6]|table)>", "\n", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    raw = html.unescape(raw)
    raw = re.sub(r"[ \t\r\f\v]+", " ", raw)
    raw = re.sub(r"\n\s+", "\n", raw)
    return re.sub(r"\n{3,}", "\n\n", raw).strip()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--out", required=True)
    parser.add_argument("--contains", action="append", default=[])
    args = parser.parse_args()

    request = Request(args.url, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(request, timeout=30) as response:
        raw = response.read().decode("utf-8", errors="replace")

    text = html_to_text(raw)
    if args.contains:
        needles = [needle.lower() for needle in args.contains]
        lines = [line for line in text.splitlines() if any(n in line.lower() for n in needles)]
        text = "\n".join(lines)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out} ({len(text)} chars)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
