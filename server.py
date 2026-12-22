from typing import Annotated
from uuid import UUID

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from simplify.applications import has_match, normalize
from simplify.postings import posting_key
from simplify.session import TrackerError
from simplify.tracker import fetch_tracker

mcp = MCPServer("Simplify")
SearchTerm = Annotated[str, Field(min_length=1, pattern=r"\S")]
Domain = Annotated[str, Field(pattern=r"^([a-zA-Z0-9-]+\.)+[a-zA-Z0-9-]+$")]


class ApplicationCheck(BaseModel):
    applied: bool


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
    False means no confirmed match. Archived applications count.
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


if __name__ == "__main__":
    mcp.run(transport="stdio")
