import re
import unicodedata
from urllib.parse import urlsplit
from uuid import UUID

from .postings import is_supported_key, normalize_key, posting_key
from .session import TrackerError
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


def supported_key(url: str | None) -> str | None:
    try:
        return posting_key(url) if url else None
    except ValueError:
        return None  # The manual form also accepts non-ATS employer links.


def tracked_key(record: TrackerRecord) -> str | None:
    if record.tracked_obj is not None:
        return normalize_key(record.tracked_obj)
    return supported_key(record.job_posting_url)


def already_recorded(
    records: list[TrackerRecord], company: str, position: str, posting_url: str | None
) -> bool:
    """Reject saved and ambiguous matches to prevent duplicates."""
    matches = [
        r
        for r in records
        if named(r.company, company) and normalize(r.job_posting_title) == position
    ]
    if posting_url:
        key = supported_key(posting_url)
        if key:
            exact = [r for r in records if tracked_key(r) == key]
            # All same-title entries are identifiable as different postings.
            if not exact and all(is_supported_key(tracked_key(r)) for r in matches):
                return False
        else:
            # A general careers URL can refer to several unrelated openings.
            exact = [r for r in matches if r.job_posting_url == posting_url]
        if matches and not exact:
            raise TrackerError(
                "An existing role has the same company and title but no matching "
                "link. Check the Simplify tracker before adding this application."
            )
        matches = exact
    if not matches:
        return False
    if len(matches) == 1 and applied(matches[0]):
        return True
    raise TrackerError(
        "Found a saved or ambiguous tracker entry. Review it in Simplify and "
        "mark the correct entry Applied there."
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
            tracked_key(r) == tracked_obj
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
