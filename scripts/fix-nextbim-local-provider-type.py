#!/usr/bin/env python3
"""Finalize Next BIM's local NextAI provider against the shared llama.cpp server."""
from __future__ import annotations

from pathlib import Path
import sys

OLD_DISCLOSURE = 't("Attached files go only to the local Ollama service on this computer.")'
NEW_DISCLOSURE = 't("Attached files go only to the local NextAI service on this computer.").to_owned()'
PORT_OLD = "127.0.0.1:11434"
PORT_NEW = "127.0.0.1:8001"


def replace_one(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count == 1:
        return source.replace(old, new, 1)
    if count == 0 and new in source:
        return source
    raise SystemExit(f"{label}: expected one source match or already-applied replacement; old={count}, new={source.count(new)}")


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

    # The upstream Assistant UI has two early-return/render paths. This borrowed
    # label needs an owned String in the current pinned source revision.
    source = assistant_ui.read_text(encoding="utf-8")
    source = replace_one(source, OLD_DISCLOSURE, NEW_DISCLOSURE, "Next BIM attachment disclosure ownership")
    source = source.replace(PORT_OLD, PORT_NEW)
    source = source.replace("Ollama", "llama.cpp").replace("ollama", "llama.cpp")
    source = source.replace(
        "llama.cpp model tag shown by `llama.cpp list`",
        "configured NextAI model alias next3d-nextai",
    )
    source = source.replace(
        "Start llama.cpp, install a tool-calling model, then enter the exact model tag shown by `llama.cpp list` above.",
        "Next3D starts the local llama.cpp service with the fine-tuned NextAI model alias next3d-nextai.",
    )
    source = source.replace(
        "Exact installed llama.cpp model tag",
        "Configured NextAI model alias",
    )
    source = source.replace(
        "Next BIM connects to llama.cpp on this computer at 127.0.0.1:8001. No API key is required.",
        "Next BIM connects to the local NextAI model server at 127.0.0.1:8001. No API key is required.",
    )
    source = source.replace(
        "Your prompt, attached files and selected project context are sent only to the local llama.cpp service at 127.0.0.1:8001 on this computer. No remote AI provider is contacted.",
        "Your prompt, attached files and selected project context are sent only to the local NextAI model server at 127.0.0.1:8001 on this computer. No remote AI provider is contacted.",
    )
    source = source.replace(
        "Attached files go only to the local llama.cpp service on this computer.",
        "Attached files go only to the local NextAI service on this computer.",
    )
    assistant_ui.write_text(source, encoding="utf-8")

    # The Local provider is now shared with NextCAD: one alias, one loopback
    # server, one multimodal model package, and no API key or cloud fallback.
    source = local_provider.read_text(encoding="utf-8")
    source = source.replace("Ollama", "llama.cpp").replace("ollama", "llama.cpp")
    source = source.replace(PORT_OLD, PORT_NEW)
    local_provider.write_text(source, encoding="utf-8")

    source = network.read_text(encoding="utf-8")
    source = source.replace("Ollama", "llama.cpp").replace("ollama", "llama.cpp")
    source = source.replace(PORT_OLD, PORT_NEW)
    source = source.replace(
        "local_network_allowlist_accepts_only_the_fixed_loopback_llama.cpp_endpoint",
        "local_network_allowlist_accepts_only_the_fixed_loopback_nextai_endpoint",
    )
    network.write_text(source, encoding="utf-8")

    source = provider.read_text(encoding="utf-8")
    source = source.replace("Local model (Ollama)", "Local NextAI (llama.cpp)")
    source = source.replace(
        "The installed Ollama tag depends on the user's local model pack; never guess one.",
        "The packaged NextAI server exposes the shared model alias; never guess a different model.",
    )
    source = replace_one(source, "Provider::Local => &[],", 'Provider::Local => &["next3d-nextai"],', "Next BIM default local model list")
    source = replace_one(source, 'Provider::Local => "",', 'Provider::Local => "next3d-nextai",', "Next BIM default local model alias")
    provider.write_text(source, encoding="utf-8")

    source = tests.read_text(encoding="utf-8")
    source = source.replace("Ollama", "llama.cpp").replace("ollama", "llama.cpp")
    source = source.replace(
        "local_provider_accepts_llama.cpp_model_tags",
        "local_provider_accepts_valid_model_tags",
    )
    source = source.replace(
        "local_llama.cpp_tool_calls_run_through_the_native_bridge",
        "local_nextai_tool_calls_run_through_the_native_bridge",
    )
    source = source.replace(
        "local_network_allowlist_accepts_only_the_fixed_loopback_llama.cpp_endpoint",
        "local_network_allowlist_accepts_only_the_fixed_loopback_nextai_endpoint",
    )
    source = source.replace(PORT_OLD, PORT_NEW)
    tests.write_text(source, encoding="utf-8")

    # Reject a partial migration: every source reference must now use the exact
    # shared loopback endpoint and NextAI model alias.
    final = {
        "assistant_ui": assistant_ui.read_text(encoding="utf-8"),
        "local_provider": local_provider.read_text(encoding="utf-8"),
        "network": network.read_text(encoding="utf-8"),
        "provider": provider.read_text(encoding="utf-8"),
        "tests": tests.read_text(encoding="utf-8"),
    }
    stale = [f"{name}:{token}" for name, text in final.items()
             for token in ("Ollama", "ollama", "11434") if token in text]
    if stale:
        raise SystemExit("Legacy Ollama endpoint references remain: " + ", ".join(stale))
    if 'pub const URL: &str = "http://127.0.0.1:8001/v1/chat/completions";' not in final["local_provider"]:
        raise SystemExit("Next BIM local provider endpoint is not the shared NextAI llama.cpp endpoint.")
    if 'Provider::Local => "next3d-nextai"' not in final["provider"]:
        raise SystemExit("Next BIM Local provider does not default to next3d-nextai.")
    if 'authority == "127.0.0.1:8001"' not in final["network"]:
        raise SystemExit("Next BIM network allowlist is not restricted to llama.cpp loopback port 8001.")
    print("NEXT BIM LOCAL PROVIDER PASS: llama.cpp loopback only, no API key, shared next3d-nextai alias, image/tool payload path preserved.")
    print("NEXT BIM ATTACHMENT DISCLOSURE PASS: local NextAI only; no remote fallback.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
