from datetime import UTC, datetime
from uuid import UUID

import httpx
from pydantic import BaseModel, Field, ValidationError

from .session import AUTH_REQUIRED, COMPANY_URL, TrackerError, TrackerSession

TRACKER_PAGE_SIZE = 500
tracker_session = TrackerSession()
UNCONFIRMED_WRITE = (
    "Could not confirm the application was recorded. Check the Simplify tracker "
    "before retrying to avoid a duplicate."
)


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
    job_posting_url: str | None
    tracked_obj: str | None
    company: TrackerCompany
    job_posting_title: str
    status_events: list[TrackerStatus]


class TrackerPage(BaseModel):
    items: list[TrackerRecord]
    page: int
    pages: int = Field(ge=0)
    total: int = Field(ge=0)


def check_status(response: httpx.Response) -> None:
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

    check_status(response)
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


class CompanyOption(BaseModel):
    id: UUID
    name: str


class CompanySearch(BaseModel):
    items: list[CompanyOption]
    total: int


class CreatedApplication(BaseModel):
    id: UUID
    company_id: UUID
    job_posting_title: str
    job_posting_url: str | None
    job_type: int
    status_events: list[TrackerStatus]


async def find_company(client: httpx.AsyncClient, company: str) -> UUID:
    try:
        response = await tracker_session.get(
            client,
            {"page": 0, "size": 100, "value": company, "workflow_completed": "false"},
            url=COMPANY_URL,
        )
    except httpx.RequestError:
        raise TrackerError("Could not reach Simplify's company search.") from None
    check_status(response)
    try:
        results = CompanySearch.model_validate_json(response.content, strict=True)
    except ValidationError:
        raise TrackerError("Simplify returned an unexpected company response.") from None
    matches = [c.id for c in results.items if c.name.strip().casefold() == company.casefold()]
    # A partial list can hide a second employer with the same name.
    if len(results.items) != results.total or len(matches) != 1:
        raise TrackerError(
            "Could not identify one exact company in Simplify. Verify the employer "
            "name in the tracker or add the application there."
        )
    return matches[0]


async def add_application(
    company: str, position: str, posting_url: str | None, job_type: int
) -> None:
    async with httpx.AsyncClient(timeout=30, trust_env=False) as client:
        company_id = await find_company(client, company)
        now = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        # Mirror Add Application's Saved -> Applied history in a single write.
        payload = {
            "company_id": str(company_id),
            "job_posting_title": position,
            "job_posting_url": posting_url,
            "job_posting_location": "",
            "job_posting_description": "",
            "job_type": job_type,
            "resume_id": None,
            "salary_low": None,
            "salary_high": None,
            "salary_period": None,
            "currency_type": "USD",
            "status_events": [{"timestamp": now, "status": s} for s in (1, 2)],
        }
        try:
            response = await tracker_session.post(client, payload)
        except httpx.RequestError:
            raise TrackerError(UNCONFIRMED_WRITE) from None
    if response.is_client_error:
        check_status(response)
    if response.status_code not in (200, 201):
        raise TrackerError(UNCONFIRMED_WRITE)
    try:
        result = CreatedApplication.model_validate_json(response.content, strict=True)
    except ValidationError:
        raise TrackerError(UNCONFIRMED_WRITE) from None
    if (
        result.company_id != company_id
        or result.job_posting_title != position
        or result.job_posting_url != posting_url
        or result.job_type != job_type
        or not any(event.status == 2 for event in result.status_events)
    ):
        raise TrackerError(UNCONFIRMED_WRITE)
