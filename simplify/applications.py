import re
import unicodedata
from urllib.parse import urlsplit
from uuid import UUID

from .postings import normalize_key
from .tracker import TrackerCompany, TrackerRecord

# Applied, screening, interviewing, offer, withdrawn, ghosted, rejected, accepted.
APPLICATION_STAGES = {2, 11, 12, 13, 21, 22, 23, 24}
# Keep meaningful symbols in names like C++, C# and .NET.
SEPARATORS = re.compile(r"[\s,()\u2010-\u2015-]+")


def normalize(value: str) -> str:
    text = unicodedata.normalize("NFKC", value).casefold()
    return SEPARATORS.sub(" ", text).strip()


def applied(record: TrackerRecord) -> bool:
    return any(e.status in APPLICATION_STAGES for e in record.status_events)


def verified_host(company: TrackerCompany) -> str | None:
    if not company.verified or not company.url:
        return None
    host = urlsplit(company.url).hostname
    return host.removeprefix("www.") if host else None


def named(employer: TrackerCompany, company: str) -> bool:
    return normalize(employer.name) == company or (
        employer.verified and normalize(employer.ats_alias or "") == company
    )


def has_match(
    records: list[TrackerRecord],
    company: str,
    position: str,
    posting_id: UUID | None,
    company_domain: str | None,
    tracked_obj: str | None = None,
) -> bool:
    # Never use a same-title application to answer for a different posting.
    if posting_id is not None:
        return any(r.job_posting_id == posting_id and applied(r) for r in records)

    host = (company_domain or "").lower().removeprefix("www.")
    if tracked_obj is not None:
        return any(
            r.tracked_obj is not None
            and normalize_key(r.tracked_obj) == tracked_obj
            and (not host or verified_host(r.company) == host)
            and applied(r)
            for r in records
        )

    # Accept a brand only with its exact verified host, never a substring.
    brand_matches = bool(host) and company == host.rpartition(".")[0]
    matches = []
    employers = set()
    for r in records:
        employer = r.company
        if not employer.name:
            continue
        if host and verified_host(employer) != host:
            continue
        if not (named(employer, company) or brand_matches):
            continue
        employers.add(normalize(employer.name))
        if normalize(r.job_posting_title) == position:
            matches.append(applied(r))

    # A saved-only opening alongside an application makes the pair ambiguous.
    return len(employers) <= 1 and bool(matches) and all(matches)
