from __future__ import annotations

import csv
import io
from collections.abc import Iterable
from datetime import datetime
from typing import Any


def cell(value: Any) -> Any:
    """Neutralise spreadsheet formulas: a cell starting with = + - @ could execute when opened."""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, str) and value.lstrip()[:1] in ("=", "+", "-", "@") or (
            isinstance(value, str) and value[:1] in ("\t", "\r")):
        return "'" + value
    return "" if value is None else value


def render(header: list[str], rows: Iterable[Iterable[Any]]) -> bytes:
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(header)
    writer.writerows([cell(v) for v in row] for row in rows)
    return ("\ufeff" + buf.getvalue()).encode("utf-8")  # BOM so Excel detects UTF-8
