from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "nextcad-ai" / "NextAI"))
from next_ai import provider


class FakeResponse:
    def __init__(self, value: dict):
        self.body = json.dumps(value).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _limit=-1):
        return self.body


class FakeOpener:
    def __init__(self, response: dict):
        self.response = response
        self.request = None
        self.timeout = None

    def open(self, request, timeout=0):
        self.request = request
        self.timeout = timeout
        return FakeResponse(self.response)


class NextAIProviderTests(unittest.TestCase):
    def test_required_line_length_is_asked_before_model_inference(self):
        tools = [{
            "name": "create_draft_line_by_length",
            "parameters": {"required": ["length"]},
        }]
        self.assertEqual(
            provider.clarification_for_missing_required_input(
                "Draw a straight horizontal line.", tools
            ),
            "What length should the line be in millimetres?",
        )
        self.assertIsNone(provider.clarification_for_missing_required_input(
            "Create a horizontal line 500 mm long.", tools
        ))
        self.assertIsNone(provider.clarification_for_missing_required_input(
            "Create one editable Part box.", tools
        ))

    def test_structured_requests_disable_qwen_reasoning_channel(self):
        payload = provider.build_payload([{"role": "user", "content": "Create a 3D box."}])
        self.assertEqual(payload["reasoning_effort"], "none")
        self.assertEqual(payload["response_format"]["type"], "json_schema")
        self.assertTrue(payload["response_format"]["json_schema"]["strict"])

    def test_chat_returns_final_content_from_the_local_server(self):
        opener = FakeOpener({
            "choices": [{
                "message": {
                    "role": "assistant",
                    "content": json.dumps({"message": "Ready.", "plan": []}),
                },
                "finish_reason": "stop",
            }]
        })
        with patch.object(provider, "build_opener", return_value=opener):
            result = provider.chat([{"role": "user", "content": "Check runtime."}])
        self.assertEqual(json.loads(result), {"message": "Ready.", "plan": []})
        sent = json.loads(opener.request.data.decode("utf-8"))
        self.assertEqual(sent["reasoning_effort"], "none")

    def test_model_only_smoke_uses_same_reasoning_mode_and_safe_diagnostics(self):
        source = (ROOT / "scripts" / "smoke_nextai_model.py").read_text(encoding="utf-8")
        self.assertIn('"reasoning_effort": "none"', source)
        self.assertIn("finish_reason", source)
        self.assertIn("reasoning_content_chars", source)
        self.assertIn("completion_tokens", source)
        self.assertIn("reasoning text is not an executable plan", source)

    def test_windows_shared_designer_client_disables_reasoning_and_diagnoses_empty_content(self):
        source = (
            ROOT / "adapters" / "dotnet-workspace" / "NextAI.DotNetWorkspace"
            / "NextAIDesignerControl.cs"
        ).read_text(encoding="utf-8")
        self.assertIn('reasoning_effort = "none"', source)
        self.assertIn("reasoning_content_chars", source)
        self.assertIn("completion_tokens", source)

    def test_empty_final_content_reports_reasoning_budget_without_exposing_reasoning(self):
        secret_reasoning = "private model reasoning must not be used as a CAD plan"
        opener = FakeOpener({
            "choices": [{
                "message": {"role": "assistant", "content": "", "reasoning_content": secret_reasoning},
                "finish_reason": "length",
            }],
            "usage": {"completion_tokens": 2048},
        })
        with patch.object(provider, "build_opener", return_value=opener):
            with self.assertRaises(provider.ProviderError) as raised:
                provider.chat([{"role": "user", "content": "Create a 3D box."}])
        message = str(raised.exception)
        self.assertIn("finish_reason='length'", message)
        self.assertIn(f"reasoning_content_chars={len(secret_reasoning)}", message)
        self.assertIn("completion_tokens=2048", message)
        self.assertNotIn(secret_reasoning, message)


if __name__ == "__main__":
    unittest.main(verbosity=2)

