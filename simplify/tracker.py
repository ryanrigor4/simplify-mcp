from uuid import UUID

import httpx
from pydantic import BaseModel, Field, ValidationError

from .session import AUTH_REQUIRED, TrackerError, TrackerSession

TRACKER_PAGE_SIZE = 500
tracker_session = TrackerSession()


class TrackerStatus(BaseModel):
    status: int


class TrackerCompany(BaseModel):
    name: str
    url: str | None
    verified: bool
    ats_alias: str | None


class TrackerRecord(BaseModel):
    id: UUID
    job_posting_id: UUID | None
    tracked_obj: str | None
    company: TrackerCompany
    job_posting_title: str
    status_events: list[TrackerStatus]


class TrackerPage(BaseModel):
    items: list[TrackerRecord]
    page: int
    pages: int = Field(ge=0)
    total: int = Field(ge=0)


async def fetch_tracker_page(client: httpx.AsyncClient, page: int) -> TrackerPage:
    try:
        response = await tracker_session.get(
            client,
            {
                "page": page,
                "size": TRACKER_PAGE_SIZE,
                "sort_by": "tracked_date",
                "sort_direction": "desc",
            },
        )
    except httpx.RequestError:
        raise TrackerError("Could not reach the Simplify tracker.") from None

    if response.status_code == 401:
        raise TrackerError(AUTH_REQUIRED)
    if response.status_code == 403:
        raise TrackerError(
            "Simplify denied tracker access (HTTP 403). Application status is unknown. "
            "Stop Simplify checks and ask the user to verify tracker access in their "
            "browser and refresh the saved session if needed."
        )
    if response.status_code == 429:
        raise TrackerError("Simplify rate-limited the request. Try again later.")
    if response.status_code != 200:
        raise TrackerError(f"Simplify returned HTTP {response.status_code}.")
    try:
        result = TrackerPage.model_validate_json(response.content, strict=True)
    except ValidationError:
        raise TrackerError("Simplify returned an unexpected tracker response.") from None
    if result.page != page:
        raise TrackerError("Simplify returned the wrong tracker page.")
    return result


async def fetch_tracker() -> list[TrackerRecord]:
    async with httpx.AsyncClient(timeout=30, trust_env=False) as client:
        first = await fetch_tracker_page(client, 0)
        records = {record.id: record for record in first.items}
        for page in range(1, first.pages):
            result = await fetch_tracker_page(client, page)
            if result.total != first.total or result.pages != first.pages:
                raise TrackerError(
                    "The Simplify tracker changed during pagination. Try again."
                )
            records.update((record.id, record) for record in result.items)

    if len(records) != first.total:
        raise TrackerError("Simplify returned an incomplete tracker list. Try again.")
    return list(records.values())
