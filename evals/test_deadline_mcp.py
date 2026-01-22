"""Contract checks against the same stdio server configured for Claude Code."""

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from tender_ai.watch import ledger  # noqa: E402

CONFIG = json.loads((ROOT / ".mcp.json").read_text())["mcpServers"]["tender-ai"]
EARLY = "Bid deadline 19/03/2027 at 14:30"
LATE = "Bid deadline 20/03/2027 at 14:30"
QUESTIONS = "Questions about proposals must reach us by 19 March 2027."


class DeadlineContract(unittest.IsolatedAsyncioTestCase):
    async def test_queue_tracks_human_resolution(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            key = "123-2027"
            with ledger.transaction(folder) as db:
                ledger.save(
                    db,
                    "example",
                    {key: {"title": "Staffing", "lot_dates": []}},
                    {"outcome": "flag_for_review", "notice": key},
                    "Missing dates",
                )
            params = StdioServerParameters(
                command=CONFIG["command"], args=CONFIG["args"], cwd=ROOT, env={"TENDER_WATCH_DIR": tmp}
            )
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()
                result = await client.call_tool("list_open_reviews", {"limit": 1})
                self.assertEqual(result.structuredContent["items"][0]["notice"], key)
                invalid = await client.call_tool("list_open_reviews", {"limit": 101})
                self.assertTrue(invalid.isError)
                ledger.resolve(folder, key, "example", "Buyer confirmed withdrawal")
                result = await client.call_tool("list_open_reviews", {})
                self.assertEqual(result.structuredContent["items"], [])

    async def test_stdio_contract(self):
        params = StdioServerParameters(command=CONFIG["command"], args=CONFIG["args"], cwd=ROOT)
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            tools = await client.list_tools()
            self.assertIn("check_bid_deadline", [tool.name for tool in tools.tools])
            cases = [
                ([QUESTIONS, EARLY], "supported", [("2027-03-19 14:30", 2)]),
                ([QUESTIONS], "missing", []),
                ([EARLY, LATE], "review", [("2027-03-19 14:30", 1), ("2027-03-20 14:30", 2)]),
                (["Bid deadline 19/03/2027"], "review", [("2027-03-19", 1)]),
            ]
            for pages, status, expected in cases:
                with self.subTest(pages=pages):
                    result = await client.call_tool("check_bid_deadline", {"pages": pages})
                    self.assertFalse(result.isError, result.content)
                    data = result.structuredContent
                    self.assertEqual(data["verification"]["status"], status)
                    matches = data["matches"]
                    self.assertCountEqual([(m["value"], m["page"]) for m in matches], expected)
                    for match in matches:
                        self.assertTrue(match["citation_checked"])
                        self.assertTrue(match["evidence"])
                        self.assertIn(match["evidence"], pages[match["page"] - 1])
            for invalid in [[], [" "], ["a" * 8001], ["page"] * 9]:
                with self.subTest(lengths=list(map(len, invalid))):
                    result = await client.call_tool("check_bid_deadline", {"pages": invalid})
                    self.assertTrue(result.isError)


if __name__ == "__main__":
    unittest.main()
