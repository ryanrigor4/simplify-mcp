import json
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent

from server import mcp
from simplify import tracker

POSTING = "11111111-0000-4000-8000-000000000001"
OTHER = "11111111-0000-4000-8000-000000000002"
GREENHOUSE_URL = "https://job-boards.greenhouse.io/acme/jobs/12345"


def record(company, title, *statuses, archived=False):
    return {
        "id": str(uuid4()),
        "job_posting_id": None,
        "job_posting_url": None,
        "tracked_obj": None,
        "company": {"name": company, "url": None, "verified": False, "ats_alias": None},
        "job_posting_title": title,
        "status_events": [{"status": code} for code in statuses],
        "date_archived": "2026-01-01T00:00:00Z" if archived else None,
    }


def page(items, number=0, pages=1, total=None):
    return httpx.Response(
        200,
        json={
            "items": items,
            "page": number,
            "pages": pages,
            "total": len(items) if total is None else total,
        },
    )


class LookupTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.get = self.enterContext(patch.object(tracker.tracker_session, "get"))

    async def check(self, company, position, expected, **identity):
        result = await mcp.call_tool(
            "has_applied", {"company": company, "position": position, **identity}
        )
        assert isinstance(result, CallToolResult)
        self.assertEqual(result.structured_content, {"applied": expected})
        (content,) = result.content
        assert isinstance(content, TextContent)
        self.assertEqual(json.loads(content.text), {"applied": expected})

    async def test_has_applied_is_read_only(self):
        tools = {tool.name: tool for tool in await mcp.list_tools()}
        self.assertEqual(set(tools), {"has_applied", "mark_applied"})
        tool = tools["has_applied"]
        assert tool.description is not None
        assert tool.annotations is not None
        assert tool.output_schema is not None
        self.assertIn("SIMPLIFY_AUTH_REQUIRED", tool.description)
        self.assertTrue(tool.annotations.read_only_hint)
        self.assertEqual(set(tool.input_schema["required"]), {"company", "position"})
        self.assertEqual(
            set(tool.input_schema["properties"]),
            {"company", "position", "posting_id", "company_domain", "posting_url"},
        )
        self.assertEqual(list(tool.output_schema["properties"]), ["applied"])

    async def test_invalid_inputs_fail_before_fetch(self):
        for args in [
            {},
            {"company": "Acme"},
            {"position": "Engineer"},
            {"company": "", "position": "Engineer"},
            {"company": "Acme", "position": " \t"},
            {"company": "Acme", "position": "---"},
            {"company": "Acme", "position": "SWE", "posting_id": "unknown"},
            {"company": "Acme", "position": "SWE", "company_domain": "example.org/job"},
        ]:
            with self.subTest(args=args), self.assertRaises(ToolError):
                await mcp.call_tool("has_applied", args)
        self.get.assert_not_awaited()

    async def test_match_requires_both_fields_on_the_same_record(self):
        self.get.return_value = page(
            [
                record("Acme", "Software Engineer, Platform (II)", 1, 2),
                record("Acme Labs", "C++ Engineer", 2),
            ]
        )
        await self.check("  ACME ", "software Engineer —  platform II", True)
        await self.check("Acme", "Software Engineer", False)
        await self.check("Acme", "C++ Engineer", False)
        await self.check("Acme Labs", "C# Engineer", False)
        await self.check("Acme Labs", "C Engineer", False)

    async def test_saved_or_empty_history_does_not_match(self):
        for statuses in [(1,), ()]:
            with self.subTest(statuses=statuses):
                self.get.return_value = page([record("Acme", "Engineer", *statuses)])
                await self.check("Acme", "Engineer", False)

    async def test_invalid_tracker_types_fail_instead_of_guessing(self):
        row = record("Acme", "Engineer", 2)
        company = row["company"]
        for invalid in [
            {"id": "not-a-uuid"},
            {"company": None},
            {"company": {**company, "name": None}},
            {"company": {**company, "verified": "yes", "ats_alias": "Brand"}},
            {"job_posting_title": None},
            {"status_events": None},
            {"status_events": [{"status": "2"}]},
        ]:
            self.get.return_value = page([{**row, **invalid}])
            with self.subTest(invalid=invalid), self.assertRaisesRegex(
                ToolError, "unexpected"
            ):
                await mcp.call_tool(
                    "has_applied", {"company": "Acme", "position": "Engineer"}
                )

    async def test_explicit_nulls_are_distinct_from_missing_fields(self):
        self.get.return_value = page([record("Acme", "Engineer", 2)])
        await self.check("Acme", "Engineer", True)
        for key in ("job_posting_id", "job_posting_url", "tracked_obj", "url", "ats_alias", "verified"):
            row = record("Acme", "Engineer", 2)
            fields = row if key in row else row["company"]
            del fields[key]
            self.get.return_value = page([row])
            with self.subTest(key=key), self.assertRaisesRegex(ToolError, "unexpected"):
                await mcp.call_tool(
                    "has_applied", {"company": "Acme", "position": "Engineer"}
                )

    async def test_posting_id_is_authoritative(self):
        application = record("Acme", "Engineer", 2)
        application["job_posting_id"] = POSTING
        self.get.return_value = page([application])
        await self.check("Brand", "Renamed role", True, posting_id=POSTING)
        await self.check("Acme", "Engineer", False, posting_id=OTHER)
        application["job_posting_id"] = None
        self.get.return_value = page([application])
        await self.check("Acme", "Engineer", False, posting_id=POSTING)

    async def test_posting_url_survives_title_changes_and_checks_the_whole_id(self):
        row = record("Acme", "Engineer", 2, archived=True)
        row["tracked_obj"] = "greenhouse:acme/jobs/12345"
        row["company"].update(verified=True, url="https://acme.example")
        self.get.return_value = page([row])
        await self.check("Acme", "Renamed", True, posting_url=GREENHOUSE_URL + "?src=abc")
        await self.check(
            "Acme",
            "Renamed",
            True,
            posting_url="https://boards.greenhouse.io/acme/jobs/12345/",
            company_domain="acme.example",
        )
        await self.check("Acme", "Engineer", False, posting_url=GREENHOUSE_URL + "6")
        await self.check(
            "Acme", "Engineer", False, posting_url=GREENHOUSE_URL.replace("acme", "other")
        )
        await self.check(
            "Acme", "Engineer", False,
            posting_url=GREENHOUSE_URL, company_domain="other.example"
        )

    async def test_url_never_falls_back_to_title_or_bare_job_number(self):
        row = record("Acme", "Engineer", 2)
        for key in (None, "greenhouse:jobs/12345"):
            with self.subTest(key=key):
                row["tracked_obj"] = key
                self.get.return_value = page([row])
                await self.check("Acme", "Engineer", False, posting_url=GREENHOUSE_URL)

    async def test_url_distinguishes_providers_and_saved_only_postings(self):
        saved = record("Acme", "Engineer", 1)
        saved["tracked_obj"] = f"ashbyhq:Acme/{POSTING}"
        submitted = record("Acme", "Engineer", 2)
        submitted["tracked_obj"] = f"lever:acme/{POSTING}"
        self.get.return_value = page([submitted, saved])
        ashby = f"https://jobs.ashbyhq.com/Acme/{POSTING}/application"
        lever = f"https://jobs.lever.co/acme/{POSTING}/apply"
        await self.check("Acme", "Engineer", False, posting_url=ashby)
        await self.check("Acme", "Renamed", True, posting_url=lever)
        saved["status_events"].append({"status": 2})
        self.get.return_value = page([submitted, saved])
        await self.check("Acme", "Renamed", True, posting_url=ashby)

    async def test_ashby_application_link_in_tracker_matches_posting(self):
        row = record("Acme", "Engineer", 2)
        row["tracked_obj"] = f"ashbyhq:Acme Labs/{POSTING}/application"
        self.get.return_value = page([row])
        url = f"https://jobs.ashbyhq.com/Acme%20Labs/{POSTING}"
        await self.check("Acme", "Renamed", True, posting_url=url)

    async def test_invalid_or_conflicting_posting_links_fail_before_fetch(self):
        query = {"company": "Acme", "position": "Engineer"}
        for url in (
            "https://example.com/acme/jobs/12345",
            "https://boards.greenhouse.io.example.com/acme/jobs/12345",
            "https://boards.greenhouse.io@other.example/acme/jobs/12345",
            "https://boards.greenhouse.io/acme/jobs/",
            "https://jobs.ashbyhq.com/acme/invalid",
            GREENHOUSE_URL + "/other",
        ):
            with self.subTest(url=url), self.assertRaises(ToolError):
                await mcp.call_tool("has_applied", {**query, "posting_url": url})
        with self.assertRaises(ToolError):
            await mcp.call_tool(
                "has_applied", {**query, "posting_id": POSTING, "posting_url": GREENHOUSE_URL}
            )
        self.get.assert_not_awaited()

    async def test_verified_domain_and_alias_require_the_full_title(self):
        title = "Product Engineer"
        row = record("Example Labs", title, 2)
        row["company"].update(
            verified=True, url="https://www.brand.example/about", ats_alias="BrandHQ"
        )
        self.get.return_value = page([row])
        await self.check("BrandHQ", title, True)
        await self.check("Brand", title, False)
        await self.check("Brand", title, True, company_domain="BRAND.example")
        await self.check("Other", title, False, company_domain="brand.example")
        await self.check("Bran", title, False, company_domain="brand.example")
        await self.check("Brand", "Engineer", False, company_domain="brand.example")
        for host in ("notbrand.example", "brand.example.com", "jobs.brand.example"):
            await self.check("Example Labs", title, False, company_domain=host)
        row["company"]["verified"] = False
        self.get.return_value = page([row])
        await self.check("BrandHQ", title, False)
        await self.check("Brand", title, False, company_domain="brand.example")

    async def test_shared_site_and_unknown_status_cannot_confirm_an_application(self):
        rows = [record("A", "Engineer", 2), record("B", "Manager", 99)]
        for row in rows:
            row["company"].update(verified=True, url="https://shared.example")
        self.get.return_value = page(rows)
        await self.check("B", "Engineer", False, company_domain="shared.example")
        await self.check("Shared", "Engineer", False, company_domain="shared.example")
        await self.check("B", "Manager", False)

    async def test_saved_and_applied_same_title_require_an_id(self):
        saved = record("Acme", "Engineer", 1)
        saved["job_posting_id"] = OTHER
        applied = record("Acme", "Engineer", 2)
        applied["job_posting_id"] = POSTING
        self.get.return_value = page([saved, applied])
        await self.check("Acme", "Engineer", False)
        await self.check("Acme", "Engineer", False, posting_id=OTHER)
        await self.check("Acme", "Engineer", True, posting_id=POSTING)

    async def test_archived_later_stage_on_another_page(self):
        self.get.side_effect = [
            page([record("Acme", "Manager", 1)], 0, 2, 2),
            page([record("Acme", "Engineer", 23, archived=True)], 1, 2, 2),
        ]
        await self.check("Acme", "Engineer", True)
        params = [call.args[1] for call in self.get.await_args_list]
        self.assertEqual([p["page"] for p in params], [0, 1])
        self.assertTrue(all("archived" not in p for p in params))

    async def test_tracker_errors_never_become_negative_results(self):
        query = {"company": "Acme", "position": "SWE"}
        items = [record("Acme", "Engineer", 2)]
        first = page(items, 0, 2, 2)
        for responses, message in [
            ([httpx.Response(401)], "SIMPLIFY_AUTH_REQUIRED"),
            ([first, httpx.Response(401)], "SIMPLIFY_AUTH_REQUIRED"),
            ([httpx.Response(403)], "denied tracker access"),
            ([httpx.Response(429)], "rate-limited"),
            ([httpx.Response(200, json={})], "unexpected"),
            ([page([], number=1)], "wrong tracker page"),
            ([first, page([], 1, 2, 1)], "changed"),
            ([first, page(items, 1, 2, 2)], "incomplete"),
        ]:
            with self.subTest(message=message):
                self.get.side_effect = responses
                with self.assertRaisesRegex(ToolError, message):
                    await mcp.call_tool("has_applied", query)
