from __future__ import annotations

from datetime import datetime, timedelta
from typing import Annotated

from fastapi import Depends
from pydantic import AwareDatetime

from app.core.errors import AppError
from app.db.base import utcnow

MAX_RANGE = timedelta(days=366)


def date_range(date_from: AwareDatetime | None = None, date_to: AwareDatetime | None = None
               ) -> tuple[datetime, datetime]:
    """Defaults to the last 7 days."""
    end = date_to or utcnow()
    start = date_from or end - timedelta(days=7)
    if start >= end:
        raise AppError("date_from must be before date_to", code="invalid_range", status_code=422)
    if end - start > MAX_RANGE:
        raise AppError("The date range cannot exceed one year", code="invalid_range", status_code=422)
    return start, end


DateRange = Annotated[tuple[datetime, datetime], Depends(date_range)]
