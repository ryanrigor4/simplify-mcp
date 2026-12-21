from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from simplify.applications import application_keys, normalize
from simplify.session import TrackerError
from simplify.tracker import fetch_tracker

mcp = MCPServer("Simplify")
SearchTerm = Annotated[str, Field(min_length=1, pattern=r"\S")]


class ApplicationCheck(BaseModel):
    applied: bool


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
async def has_applied(company: SearchTerm, position: SearchTerm) -> ApplicationCheck:
    """Check one company and full position title in Simplify.

    Both must match the same application, ignoring case, spacing, commas,
    parentheses and dashes. Archived and later stages count. Saved-only jobs
    do not. A false result means no matching pair was found in the tracker.
    """
    key = normalize(company), normalize(position)
    if not all(key):
        raise ToolError("Provide a nonblank company and position.")
    try:
        records = await fetch_tracker()
    except TrackerError as exc:
        raise ToolError(str(exc)) from exc
    return ApplicationCheck(applied=key in application_keys(records))


if __name__ == "__main__":
    mcp.run(transport="stdio")
