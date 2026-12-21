import json
import unittest
from unittest.mock import patch

import httpx
from mcp.server.mcpserver.exceptions import ToolError

from server import mcp
from simplify import tracker


def record(record_id, company, title, *statuses, archived=False):
    return {
        "id": record_id,
        "company": {"name": company} if company else None,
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

    async def check(self, company, position, expected):
        result = await mcp.call_tool(
            "has_applied", {"company": company, "position": position}
        )
        self.assertEqual(result.structured_content, {"applied": expected})
        self.assertEqual(len(result.content), 1)
        self.assertEqual(json.loads(result.content[0].text), {"applied": expected})

    async def test_only_a_read_only_pair_lookup_is_exposed(self):
        (tool,) = await mcp.list_tools()
        self.assertEqual(tool.name, "has_applied")
        self.assertTrue(tool.annotations.read_only_hint)
        self.assertEqual(set(tool.input_schema["required"]), {"company", "position"})
        self.assertEqual(set(tool.input_schema["properties"]), {"company", "position"})
        self.assertEqual(list(tool.output_schema["properties"]), ["applied"])

    async def test_invalid_inputs_fail_before_fetch(self):
        for args in [
            {},
            {"company": "Acme"},
            {"position": "Engineer"},
            {"company": "", "position": "Engineer"},
            {"company": "Acme", "position": " \t"},
            {"company": "Acme", "position": "---"},
        ]:
            with self.subTest(args=args), self.assertRaises(ToolError):
                await mcp.call_tool("has_applied", args)
        self.get.assert_not_awaited()

    async def test_match_requires_both_fields_on_the_same_record(self):
        self.get.return_value = page(
            [
                record("1", "Acme", "Software Engineer, Platform (II)", 1, 2),
                record("2", "Acme Labs", "C++ Engineer", 2),
            ]
        )
        await self.check("  ACME ", "software Engineer —  platform II", True)
        await self.check("Acme", "Software Engineer", False)
        await self.check("Acme", "C++ Engineer", False)
        await self.check("Acme Labs", "C# Engineer", False)
        await self.check("Acme Labs", "C Engineer", False)

    async def test_saved_or_incomplete_records_do_not_match(self):
        self.get.return_value = page(
            [
                record("1", "Acme", "Engineer", 1),
                record("2", "Acme", "Engineer"),
                record("3", None, "Engineer", 2),
                record("4", "Acme", None, 2),
                {**record("5", "Acme", "Engineer"), "status_events": None},
            ]
        )
        await self.check("Acme", "Engineer", False)

    async def test_archived_later_stage_beats_saved_duplicate_on_another_page(self):
        self.get.side_effect = [
            page([record("1", "Acme", "Engineer", 1)], 0, 2, 2),
            page([record("2", "Acme", "Engineer", 23, archived=True)], 1, 2, 2),
        ]
        await self.check("Acme", "Engineer", True)
        params = [call.args[1] for call in self.get.await_args_list]
        self.assertEqual([p["page"] for p in params], [0, 1])
        self.assertTrue(all("archived" not in p for p in params))

    async def test_tracker_errors_never_become_negative_results(self):
        query = {"company": "Acme", "position": "SWE"}
        items = [record("1", "Acme", "Engineer", 2)]
        first = page(items, 0, 2, 2)
        for responses, message in [
            ([httpx.Response(401)], "Sign in"),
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
