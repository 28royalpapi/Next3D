from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PATCH = ROOT / "scripts" / "fix-nextbim-local-provider-type.py"


class NextBIMLocalRuntimeMigrationTests(unittest.TestCase):
    def test_migration_rewrites_ollama_to_shared_local_nextai_alias(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)

            def put(relative: str, source: str) -> Path:
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source, encoding="utf-8")
                return path

            ui = put(
                "crates/ui-egui/src/assistant.rs",
                'let hint = "Exact installed Ollama model tag";\n'
                'let connect = "Next BIM connects to Ollama on this computer at 127.0.0.1:11434. No API key is required.";\n'
                'let instructions = "Start Ollama, install a tool-calling model, then enter the exact model tag shown by `ollama list` above.";\n'
                'let disclosure = "Your prompt, attached files and selected project context are sent only to the local Ollama service at 127.0.0.1:11434 on this computer. No remote AI provider is contacted.";\n'
                't("Attached files go only to the local Ollama service on this computer.");\n',
                'let credit = "Designed by Yakub Muhammed Olajuwon";\\n'
                'provider: Provider::Anthropic,\\n'
                '            model: Provider::Anthropic.default_model().into(),\\n'
            )
            local = put(
                "crates/assistant/src/local.rs",
                'pub const URL: &str = "http://127.0.0.1:11434/v1/chat/completions";\n'
                '//! Local Ollama provider with image and tool calls.\n',
            )
            net = put(
                "crates/assistant/src/net.rs",
                'let authority = "127.0.0.1:11434";\n'
                'fn local_network_allowlist_accepts_only_the_fixed_loopback_ollama_endpoint() {}\n',
            )
            lib = put(
                "crates/assistant/src/lib.rs",
                'Provider::Local => "Local model (Ollama)",\n'
                'Provider::Local => &[],\n'
                'Provider::Local => "",\n'
                'pub fn default_model(self) -> &\'static str {\n'
                '    match self {\n'
                '        Provider::Local => "",\n'
                '        _ => self.models()[0],\n'
                '    }\n'
                '}\n',
            )
            tests = put(
                "crates/assistant/src/tests.rs",
                'fn local_provider_accepts_ollama_model_tags() {}\n'
                'fn local_network_allowlist_accepts_only_the_fixed_loopback_ollama_endpoint() {}\n'
                'fn local_ollama_tool_calls_run_through_the_native_bridge() {}\n'
                'let url = "http://127.0.0.1:11434/v1/chat/completions";\n',
            )

            result = subprocess.run(
                [sys.executable, str(PATCH), str(root)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            self.assertIn("127.0.0.1:8001/v1/chat/completions", local.read_text(encoding="utf-8"))
            self.assertIn('Provider::Local => "next3d-nextai"', lib.read_text(encoding="utf-8"))
            self.assertIn('Provider::Local => ""', lib.read_text(encoding="utf-8"))
            self.assertIn('authority == "127.0.0.1:8001"', net.read_text(encoding="utf-8"))
            self.assertIn("NextAI (Local)", lib.read_text(encoding="utf-8"))
            self.assertIn("provider: Provider::Local", ui.read_text(encoding="utf-8"))
            self.assertIn("Designed by Yakub Muhammed Olajuwon", ui.read_text(encoding="utf-8"))
            self.assertIn("Designed by Yakub Muhammed Olajuwon", ui.read_text(encoding="utf-8"))
            for path in (ui, local, net, lib, tests):
                source = path.read_text(encoding="utf-8")
                self.assertNotIn("Ollama", source)
                self.assertNotIn("ollama", source)
                self.assertNotIn("11434", source)
                self.assertNotIn("llama.cpp list", source)
            self.assertIn("local_nextai_tool_calls_run_through_the_native_bridge", tests.read_text(encoding="utf-8"))

            # The migration must be safely repeatable.
            second = subprocess.run(
                [sys.executable, str(PATCH), str(root)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(second.returncode, 0, second.stdout + second.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
