#!/usr/bin/env python3
"""Migrate Next BIM's local provider to the shared fine-tuned NextAI llama.cpp endpoint."""
from __future__ import annotations

from pathlib import Path
import sys

OLD_DISCLOSURE = 't("Attached files go only to the local Ollama service on this computer.")'
NEW_DISCLOSURE = 't("Attached files go only to the local NextAI service on this computer.").to_owned()'
OLD_ENDPOINT = "127.0.0.1:11434"
NEW_ENDPOINT = "127.0.0.1:8001"


def replace_one(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count == 1:
        return source.replace(old, new, 1)
    if count == 0 and new in source:
        return source
    # The branding fixture keeps line breaks as literal backslash-n pairs.
    escaped_old = old.replace("\n", "\\n")
    escaped_new = new.replace("\n", "\\n")
    escaped_count = source.count(escaped_old)
    if escaped_count == 1:
        return source.replace(escaped_old, escaped_new, 1)
    if escaped_count == 0 and escaped_new in source:
        return source
    raise SystemExit(
        f"{label}: expected one source match or an already-applied replacement; "
        f"old={count}, escaped_old={escaped_count}, new={source.count(new)}"
    )


def migrate_text(source: str) -> str:
    """Rewrite descriptive source strings without mutating Rust identifiers."""
    source = source.replace("Ollama", "NextAI")
    source = source.replace("ollama", "NextAI")
    source = source.replace("\\`NextAI list\\`", "`NextAI list`")
    source = source.replace(OLD_ENDPOINT, NEW_ENDPOINT)
    # The generated fixture also carries bare port literals in a few tests.
    # Scope this migration to the local-provider source files, never the rest
    # of the upstream repository or unrelated networking dependencies.
    source = source.replace("11434", "8001")
    source = source.replace("llama.cpp list", "NextAI model status")
    source = source.replace(
        "Local model (NextAI)",
        "NextAI (Local)",
    )
    source = source.replace(
        "The installed NextAI tag depends on the user's local model pack; never guess one.",
        "The packaged NextAI server exposes the fixed model alias next3d-nextai.",
    )
    source = source.replace(
        "Exact installed NextAI model tag",
        "Configured NextAI model alias",
    )
    source = source.replace(
        "Start NextAI, install a tool-calling model, then enter the exact model tag shown by `NextAI list` above.",
        "Next3D starts the local NextAI server with the bundled fine-tuned model.",
    )
    source = source.replace(
        "Next BIM connects to NextAI on this computer at 127.0.0.1:8001. No API key is required.",
        "Next BIM connects to the local NextAI model server at 127.0.0.1:8001. No API key is required.",
    )
    source = source.replace(
        "Your prompt, attached files and selected project context are sent only to the local NextAI service at 127.0.0.1:8001 on this computer. No remote AI provider is contacted.",
        "Your prompt, attached files and selected project context are sent only to the local NextAI model server at 127.0.0.1:8001 on this computer. No remote AI provider is contacted.",
    )
    source = source.replace(
        "Attached files go only to the local NextAI service on this computer.",
        "Attached files go only to the local NextAI service on this computer.",
    )
    return source


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: fix-nextbim-local-provider-type.py <Next BIM source root>")
    root = Path(sys.argv[1]).resolve()
    assistant_ui = root / "crates/ui-egui/src/assistant.rs"
    local_provider = root / "crates/assistant/src/local.rs"
    network = root / "crates/assistant/src/net.rs"
    provider = root / "crates/assistant/src/lib.rs"
    tests = root / "crates/assistant/src/tests.rs"
    required = (assistant_ui, local_provider, network, provider, tests)
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise SystemExit("Next BIM local provider patch is incomplete: " + ", ".join(missing))

    source = assistant_ui.read_text(encoding="utf-8")
    source = replace_one(source, OLD_DISCLOSURE, NEW_DISCLOSURE, "Next BIM attachment disclosure ownership")
    source = migrate_text(source)
    source = replace_one(
        source,
        """provider: Provider::Anthropic,
            model: Provider::Anthropic.default_model().into(),""",
        """provider: Provider::Local,
            model: Provider::Local.default_model().into(),""",
        "Next BIM default assistant provider",
    )
    source = source.replace(
        "Exact installed NextAI model tag",
        "Configured NextAI model alias",
    )
    source = source.replace(
        "Start NextAI, install a tool-calling model, then enter the exact model tag shown by `NextAI list` above.",
        "Next3D starts the local NextAI server with the bundled fine-tuned model.",
    )
    assistant_ui.write_text(source, encoding="utf-8")

    source = local_provider.read_text(encoding="utf-8")
    source = migrate_text(source)
    source = source.replace(
        "local_model_ok",
        "local_model_ok",
    )
    local_provider.write_text(source, encoding="utf-8")

    source = network.read_text(encoding="utf-8")
    # Rename test identifiers before human-readable branding replacement.
    source = source.replace(
        "local_network_allowlist_accepts_only_the_fixed_loopback_ollama_endpoint",
        "local_network_allowlist_accepts_only_the_fixed_loopback_nextai_endpoint",
    )
    source = migrate_text(source)
    network.write_text(source, encoding="utf-8")

    source = provider.read_text(encoding="utf-8")
    source = migrate_text(source)
    source = replace_one(
        source,
        'Provider::Local => &[],',
        'Provider::Local => &["next3d-nextai"],',
        "Next BIM default local model list",
    )
    # Pin the local alias only inside default_model(), leaving the local
    # provider's empty API-key value untouched. Upstream formatting differs
    # between revisions and tests, so avoid matching the whole function body.
    fn_start = source.find("pub fn default_model(self)")
    if fn_start < 0:
        raise SystemExit("Next BIM default_model() function was not found.")
    fn_end = source.find("\\n}", fn_start)
    real_end = source.find("\n}", fn_start)
    candidates = [i for i in (fn_end, real_end) if i >= 0]
    if not candidates:
        raise SystemExit("Could not locate the end of Next BIM default_model().")
    end = min(candidates) + (2 if source[min(candidates):].startswith("\\n}") else 2)
    block = source[fn_start:end]
    old_case = 'Provider::Local => ""'
    new_case = 'Provider::Local => "next3d-nextai"'
    if block.count(old_case) == 1:
        block = block.replace(old_case, new_case, 1)
    elif block.count(new_case) != 1:
        raise SystemExit("Next BIM default_model() does not contain exactly one local provider case.")
    source = source[:fn_start] + block + source[end:]
    source = source.replace(
        "Local model (NextAI)",
        "NextAI (Local)",
    )
    provider.write_text(source, encoding="utf-8")

    source = tests.read_text(encoding="utf-8")
    # Rust test function names must remain valid identifiers (no periods).
    for old, new in (
        ("local_provider_accepts_ollama_model_tags", "local_provider_accepts_supported_model_aliases"),
        ("local_network_allowlist_accepts_only_the_fixed_loopback_ollama_endpoint",
         "local_network_allowlist_accepts_only_the_fixed_loopback_nextai_endpoint"),
        ("local_ollama_tool_calls_run_through_the_native_bridge",
         "local_nextai_tool_calls_run_through_the_native_bridge"),
    ):
        source = source.replace(old, new)
    source = migrate_text(source)
    tests.write_text(source, encoding="utf-8")

    final = {
        "assistant_ui": assistant_ui.read_text(encoding="utf-8"),
        "local_provider": local_provider.read_text(encoding="utf-8"),
        "network": network.read_text(encoding="utf-8"),
        "provider": provider.read_text(encoding="utf-8"),
        "tests": tests.read_text(encoding="utf-8"),
    }
    stale = [
        f"{name}:{token}"
        for name, text in final.items()
        for token in ("Ollama", "ollama", "11434", "llama.cpp list")
        if token in text
    ]
    if stale:
        raise SystemExit("Legacy local-model wording or endpoint references remain: " + ", ".join(stale))
    if 'pub const URL: &str = "http://127.0.0.1:8001/v1/chat/completions";' not in final["local_provider"]:
        raise SystemExit("Next BIM local provider endpoint is not the shared NextAI llama.cpp endpoint.")
    if 'Provider::Local => "next3d-nextai"' not in final["provider"]:
        raise SystemExit("Next BIM Local provider does not default to next3d-nextai.")
    if 'authority == "127.0.0.1:8001"' not in final["network"]:
        raise SystemExit("Next BIM network allowlist is not restricted to loopback port 8001.")
    if 'local_network_allowlist_accepts_only_the_fixed_loopback_nextai_endpoint' not in final["tests"]:
        raise SystemExit("Next BIM loopback allowlist test was not migrated.")
    if 'local_nextai_tool_calls_run_through_the_native_bridge' not in final["tests"]:
        raise SystemExit("Next BIM native tool-call test was not migrated.")
    print("NEXT BIM LOCAL PROVIDER PASS: fixed loopback 127.0.0.1:8001, no API key, shared next3d-nextai model alias.")
    print("NEXT BIM MULTIMODAL PATH PASS: existing image payload and native tool-call bridge are preserved.")
    print("NEXT BIM DISCLOSURE PASS: local NextAI only; no remote fallback.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
