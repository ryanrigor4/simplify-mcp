"""Convert supported employer links to Simplify's tracked_obj identifier locally."""

import re
from urllib.parse import urlsplit

BOARD = r"[a-z0-9_][a-z0-9_.-]*(?: [a-z0-9_.-]+)*"
UUID_PATH = r"[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}"
BOARDS = {
    "job-boards.greenhouse.io": "greenhouse",
    "boards.greenhouse.io": "greenhouse",
    "jobs.ashbyhq.com": "ashbyhq",
    "jobs.lever.co": "lever",
}


def normalize_key(key: str) -> str:
    key = key.lower().replace("%20", " ").removesuffix("/")
    if key.startswith("ashbyhq:"):
        return key.removesuffix("/application")
    if key.startswith("lever:"):
        return key.removesuffix("/apply")
    return key


def posting_key(url: str) -> str:
    parts = urlsplit(url)
    provider = BOARDS.get(parts.netloc.lower())
    if parts.scheme == "https" and provider:
        key = normalize_key(f"{provider}:{parts.path.removeprefix('/')}")
        path = r"jobs/[0-9]+" if provider == "greenhouse" else UUID_PATH
        if re.fullmatch(rf"{provider}:{BOARD}/{path}", key):
            return key
    raise ValueError("Unsupported posting URL")
