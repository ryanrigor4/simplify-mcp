import asyncio
from typing import Annotated, Literal
from uuid import UUID

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field, HttpUrl

from simplify.applications import already_recorded, has_match, normalize
from simplify.postings import posting_key
from simplify.session import TrackerError
from simplify.tracker import add_application, fetch_tracker

mcp = MCPServer("Simplify")
SearchTerm = Annotated[str, Field(min_length=1, pattern=r"\S")]
Domain = Annotated[str, Field(pattern=r"^([a-zA-Z0-9-]+\.)+[a-zA-Z0-9-]+$")]
JOB_TYPES = {"internship": 1, "full_time": 2, "part_time": 3, "contract": 4}
write_lock = asyncio.Lock()


class ApplicationCheck(BaseModel):
    applied: bool


class ApplicationMark(BaseModel):
    applied: Literal[True] = True
    created: bool


@mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
async def has_applied(
    company: SearchTerm,
    position: SearchTerm,
    posting_id: UUID | None = None,
    company_domain: Domain | None = None,
    posting_url: str | None = None,
) -> ApplicationCheck:
    """Check a company and full posted title in Simplify.

    Prefer the Simplify posting_id from /p/<UUID> or a direct Greenhouse,
    Ashby or Lever posting_url. Use only one. Exact IDs override titles.
    Otherwise use the employer's verified company_domain (example.com, never
    a job board) for alternate brands, or the exact employer name and title.
    False means no confirmed match. Archived applications count. This is
    read-only. Use mark_applied to record a confirmed submission.
    On SIMPLIFY_AUTH_REQUIRED, stop checks and tell the user how to refresh.
    """
    company, position = normalize(company), normalize(position)
    if not company or not position:
        raise ToolError("Provide a nonblank company and position.")
    if posting_id is not None and posting_url is not None:
        raise ToolError("Provide either posting_id or posting_url.")
    try:
        tracked_obj = posting_key(posting_url) if posting_url is not None else None
    except ValueError:
        raise ToolError(
            "Provide a direct HTTPS Greenhouse, Ashby or Lever job posting URL."
        ) from None
    try:
        records = await fetch_tracker()
    except TrackerError as exc:
        raise ToolError(str(exc)) from exc
    return ApplicationCheck(
        applied=has_match(
            records, company, position, posting_id, company_domain, tracked_obj
        )
    )


@mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False))
async def mark_applied(
    company: SearchTerm,
    position: SearchTerm,
    posting_url: HttpUrl | None = None,
    job_type: Literal["full_time", "internship", "part_time", "contract"] = "full_time",
) -> ApplicationMark:
    """Record a confirmed submission as Applied in the user's Simplify tracker now.

    This writes to the tracker and never submits anything to an employer.
    Use only after the user confirms they applied or you observe a successful
    submission. For a lookup, use has_applied. A negative lookup alone is
    never a reason to mark a job applied.

    Provide the exact Simplify employer name and full job title. Include a
    public posting_url when available. job_type defaults to full_time.
    created=false means the application was already tracked. Review saved
    or ambiguous matches in Simplify. Check the tracker before retrying an
    uncertain write. On SIMPLIFY_AUTH_REQUIRED, stop and request session refresh.
    """
    company, position = company.strip(), position.strip()
    employer, title = normalize(company), normalize(position)
    if not employer or not title:
        raise ToolError("Provide a nonblank company and position.")
    if posting_url and (posting_url.username or posting_url.password):
        raise ToolError("Provide a public job posting URL without credentials.")
    url = str(posting_url) if posting_url else None
    try:
        # Keep parallel calls in this server from both passing the duplicate check.
        async with write_lock:
            records = await fetch_tracker()
            if already_recorded(records, employer, title, url):
                return ApplicationMark(created=False)
            await add_application(company, position, url, JOB_TYPES[job_type])
    except TrackerError as exc:
        raise ToolError(str(exc)) from exc
    return ApplicationMark(created=True)


if __name__ == "__main__":
    mcp.run(transport="stdio")
