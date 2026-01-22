import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tender_ai.watch.models import choose_action


@patch.dict(os.environ, {"ANTHROPIC_MODEL": "test", "ANTHROPIC_API_KEY": "fixture"})
class ClaudeAdapterTests(unittest.TestCase):
    @patch("tender_ai.watch.models.time.sleep")
    @patch("tender_ai.watch.models.requests.post")
    def test_rate_limit_then_forced_tool(self, post, sleep):
        decision = {"action": "handoff", "notice": "1-2027", "reason": "On-site services"}
        response = Mock(status_code=200)
        response.json.return_value = {"content": [{"type": "tool_use", "name": "act", "input": decision}]}
        post.side_effect = [Mock(status_code=429, headers={"Retry-After": "2"}), response]
        self.assertEqual(choose_action("claude", "Scout", [], ["handoff"]), decision)
        sleep.assert_called_once_with(2)
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["tool_choice"]["name"], "act")
        self.assertEqual(payload["tools"][0]["input_schema"]["properties"]["action"]["enum"], ["handoff"])

    @patch("tender_ai.watch.models.requests.post")
    def test_auth_failure_and_text_only_response(self, post):
        post.return_value.status_code = 401
        post.return_value.raise_for_status.side_effect = requests.HTTPError("401")
        with self.assertRaises(requests.HTTPError):
            choose_action("claude", "Scout", [], ["handoff"])
        post.assert_called_once()
        post.return_value.status_code = 200
        post.return_value.raise_for_status.side_effect = None
        post.return_value.json.return_value = {"content": [{"type": "text", "text": "OK"}]}
        with self.assertRaisesRegex(ValueError, "no act tool call"):
            choose_action("claude", "Scout", [], ["handoff"])
