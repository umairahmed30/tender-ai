import json
import unittest
from unittest.mock import patch

from tender_ai.watch.models import choose_action


class OllamaAdapterTests(unittest.TestCase):
    @patch("tender_ai.watch.models.requests.Session")
    def test_sends_allowed_actions_to_loopback(self, session_factory):
        decision = {"action": "handoff", "notice": "12-2026", "reason": "Staffing opportunity"}
        session = session_factory.return_value.__enter__.return_value
        session.post.return_value.json.return_value = {"message": {"content": json.dumps(decision)}}

        self.assertEqual(choose_action("ollama", "Scout", [], ["handoff"]), decision)
        self.assertFalse(session.trust_env)
        self.assertEqual(session.post.call_args.args[0], "http://127.0.0.1:11434/api/chat")
        request = session.post.call_args.kwargs
        self.assertFalse(request["allow_redirects"])
        self.assertEqual(request["json"]["format"]["properties"]["action"]["enum"], ["handoff"])
