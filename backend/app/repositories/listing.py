"""Shared list-query helpers."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Page
from app.core.errors import AppError


def like(term: str) -> str:
    """Escape LIKE wildcards so user input is matched literally (use with escape='\\\\')."""
    return "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def ordering(sort: str, allowed: dict[str, Any], tiebreak: Any) -> list[Any]:
    """Translate `field` / `-field` using a whitelist; never interpolates client input."""
    name = sort.removeprefix("-")
    if name not in allowed:
        raise AppError(f"Cannot sort by '{name}'", code="invalid_sort", status_code=422,
                       details={"allowed": sorted(allowed)})
    col = allowed[name]
    return [col.desc().nulls_last() if sort.startswith("-") else col.asc().nulls_last(), tiebreak]


async def paginate(db: AsyncSession, stmt: Select, page: Page, order: list[Any]) -> tuple[list[Any], int]:
    total = await db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = (await db.execute(stmt.order_by(*order).offset(page.offset).limit(page.page_size))).all()
    return list(rows), total


def page_out(items: list[Any], total: int, page: Page) -> dict[str, Any]:
    return {"items": items, "total": total, "page": page.page, "page_size": page.page_size}
