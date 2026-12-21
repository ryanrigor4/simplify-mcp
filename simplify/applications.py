import re
import unicodedata
from collections.abc import Iterable, Iterator

from .tracker import TrackerRecord

SAVED = 1
# Keep meaningful symbols in names like C++, C# and .NET.
SEPARATORS = re.compile(r"[\s,()\u2010-\u2015-]+")


def normalize(value: str) -> str:
    text = unicodedata.normalize("NFKC", value).casefold()
    return SEPARATORS.sub(" ", text).strip()


def application_keys(records: Iterable[TrackerRecord]) -> Iterator[tuple[str, str]]:
    """Yield company/title pairs so a lookup can stop at the first match."""
    for record in records:
        # As on the tracker board, any stage above saved counts as applied.
        if not any(event.status > SAVED for event in record.status_events or []):
            continue
        if record.company and record.company.name and record.job_posting_title:
            yield normalize(record.company.name), normalize(record.job_posting_title)
