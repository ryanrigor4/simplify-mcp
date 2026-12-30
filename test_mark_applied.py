import json
import os
import unittest
from datetime import datetime
from unittest.mock import patch
from uuid import uuid4

import httpx
from mcp.server.mcpserver.exceptions import ToolError

from server import mcp
from simplify import tracker
from simplify.session import TrackerSession
from test_lookup import GREENHOUSE_URL, page, record

ROLE = {"company": "Acme", "position": "C++ Engineer"}
ACME = {"id": str(uuid4()), "name": "Acme"}


def companies(*items):
    return httpx.Response(
        200, json={"items": list(items), "page": 0, "pages": 1, "total": len(items)}
    )


def application(url=None, job_type=2):
    # Manual applications retain the URL but have no tracked_obj.
    row = record(ACME["name"], ROLE["position"], 1, 2)
    row.update(company_id=ACME["id"], job_posting_url=url, job_type=job_type)
    return row


class MarkAppliedTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(os.environ, {"SIMPLIFY_REFRESH": "refresh", "SIMPLIFY_CSRF": "csrf"})
        )
        self.enterContext(patch.object(tracker, "tracker_session", TrackerSession()))
        self.send = self.enterContext(
            patch.object(httpx.AsyncHTTPTransport, "handle_async_request")
        )

    async def test_agent_can_distinguish_recording_from_submission(self):
        tool = next(t for t in await mcp.list_tools() if t.name == "mark_applied")
        self.assertFalse(tool.annotations.read_only_hint)
        self.assertFalse(tool.annotations.destructive_hint)
        self.assertEqual(set(tool.input_schema["required"]), {"company", "position"})
        self.assertIn("SIMPLIFY_AUTH_REQUIRED", tool.description)
        self.assertIn("submit", tool.description.lower())

    async def test_mark_then_check_and_repeat_without_another_post(self):
        row = application(GREENHOUSE_URL, job_type=1)
        self.send.side_effect = [
            page([]),
            companies({"id": str(uuid4()), "name": "Acme Labs"}, ACME),
            httpx.Response(200, json=row),
            page([row]),
            page([row]),
        ]
        args = {**ROLE, "posting_url": GREENHOUSE_URL}
        first = await mcp.call_tool(
            "mark_applied", {**args, "position": " C++ Engineer ", "job_type": "internship"}
        )
        self.assertEqual(first.structured_content, {"applied": True, "created": True})
        check = await mcp.call_tool(
            "has_applied", {**args, "posting_url": GREENHOUSE_URL + "?ref=ad"}
        )
        self.assertEqual(check.structured_content, {"applied": True})
        repeat = await mcp.call_tool("mark_applied", args)
        self.assertEqual(repeat.structured_content, {"applied": True, "created": False})

        requests = [call.args[0] for call in self.send.await_args_list]
        self.assertEqual([r.method for r in requests], ["GET", "GET", "POST", "GET", "GET"])
        lookup, save = requests[1:3]
        self.assertEqual(lookup.url.path, "/v2/company/")
        self.assertEqual(lookup.url.params["value"], "Acme")
        self.assertEqual(
            str(save.url), "https://api.simplify.jobs/v2/candidate/me/tracker/dunder/save"
        )
        self.assertEqual(save.headers["X-CSRF-Token"], "csrf")
        data = json.loads(save.content)
        self.assertEqual(data["company_id"], ACME["id"])
        self.assertEqual(data["job_posting_title"], ROLE["position"])
        self.assertEqual(data["job_posting_url"], GREENHOUSE_URL)
        self.assertEqual(data["job_type"], 1)
        self.assertEqual([e["status"] for e in data["status_events"]], [1, 2])
        for event in data["status_events"]:
            self.assertIsNotNone(datetime.fromisoformat(event["timestamp"]).tzinfo)

    async def test_distinct_jobs_can_share_a_title_or_a_careers_page(self):
        other = record("Acme", "C++ Engineer", 2)
        other["tracked_obj"] = "greenhouse:acme/jobs/789"
        careers = "https://example.org/careers"
        shared = record("Acme", "Designer", 2)
        shared["job_posting_url"] = careers
        for previous, link in [(other, GREENHOUSE_URL), (shared, careers)]:
            with self.subTest(link=link):
                self.send.side_effect = [
                    page([previous]), companies(ACME), httpx.Response(200, json=application(link))
                ]
                result = await mcp.call_tool("mark_applied", {**ROLE, "posting_url": link})
                self.assertTrue(result.structured_content["created"])

    async def test_company_and_title_alone_record_a_full_time_application(self):
        self.send.side_effect = [
            page([]), companies(ACME), httpx.Response(201, json=application())
        ]
        result = await mcp.call_tool("mark_applied", ROLE)
        self.assertEqual(result.structured_content, {"applied": True, "created": True})
        data = json.loads(self.send.await_args.args[0].content)
        self.assertEqual(data["job_type"], 2)
        self.assertIsNone(data["job_posting_url"])

    async def test_invalid_inputs_never_reach_simplify(self):
        for invalid in [
            {"company": "  "}, {"position": "---"}, {"job_type": "unknown"},
            {"posting_url": "file:///tmp/job"}, {"posting_url": "https://me:pw@example.com"},
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ToolError):
                await mcp.call_tool("mark_applied", {**ROLE, **invalid})
        self.send.assert_not_awaited()

    async def test_missing_ambiguous_or_incomplete_company_results_never_post(self):
        for choices in [
            companies(),
            companies(ACME, {**ACME, "id": str(uuid4())}),
            httpx.Response(200, json={"items": [ACME], "total": 2}),
        ]:
            self.send.side_effect = [page([]), choices]
            with self.subTest(choices=choices), self.assertRaisesRegex(ToolError, "company"):
                await mcp.call_tool("mark_applied", ROLE)
        self.assertTrue(all(c.args[0].method == "GET" for c in self.send.await_args_list))

    async def test_saved_only_is_not_duplicated_or_reported_as_applied(self):
        self.send.side_effect = [page([record("Acme", "C++ Engineer", 1)])]
        with self.assertRaisesRegex(ToolError, "tracker"):
            await mcp.call_tool("mark_applied", ROLE)
        self.send.assert_awaited_once()

    async def test_rejected_write_reports_auth_failure_without_sensitive_details(self):
        self.send.side_effect = [
            page([]), companies(ACME), httpx.Response(401, text="private details")
        ]
        with self.assertRaisesRegex(ToolError, "SIMPLIFY_AUTH_REQUIRED") as error:
            await mcp.call_tool("mark_applied", ROLE)
        self.assertNotIn("private details", str(error.exception))
        self.assertEqual(self.send.await_count, 3)

    async def test_uncertain_writes_are_not_retried_or_reported_as_success(self):
        for response in [
            httpx.ReadTimeout("private details"),
            httpx.Response(500, text="private details"),
            httpx.Response(204),
            httpx.Response(200, json={**application(), "status_events": [{"status": 1}]}),
            httpx.Response(200, json={**application(), "job_posting_title": "Another role"}),
            httpx.Response(200, json={**application(), "company_id": str(uuid4())}),
        ]:
            self.send.reset_mock()
            self.send.side_effect = [page([]), companies(ACME), response]
            with self.subTest(response=response), self.assertRaises(ToolError) as error:
                await mcp.call_tool("mark_applied", ROLE)
            self.assertNotIn("private details", str(error.exception))
            self.assertIn("tracker", str(error.exception))
            self.assertEqual(self.send.await_count, 3)
