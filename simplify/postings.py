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


def is_supported_key(key: str | None) -> bool:
    if not key:
        return False
    provider = key.partition(":")[0]
    if provider not in BOARDS.values():
        return False
    path = r"jobs/[0-9]+" if provider == "greenhouse" else UUID_PATH
    return re.fullmatch(rf"{provider}:{BOARD}/{path}", key) is not None


def posting_key(url: str) -> str:
    parts = urlsplit(url)
    provider = BOARDS.get(parts.netloc.lower())
    if parts.scheme == "https" and provider:
        key = normalize_key(f"{provider}:{parts.path.removeprefix('/')}")
        if is_supported_key(key):
            return key
    raise ValueError("Unsupported posting URL")
