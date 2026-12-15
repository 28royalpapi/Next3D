#!/usr/bin/env python3
"""Inspect and pin a candidate shared building-model engine without launching a GUI."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = ROOT / "research" / "vendor" / "3d-new-era-ai"
OUT = ROOT / "artifacts" / "3d-new-era-engine-evaluation"
PIN = "3b9bf5909f8050e6b27e9fcf20a055e72b00fecb"


def require(path: str, terms: tuple[str, ...]) -> dict:
    file = UPSTREAM / path
    if not file.is_file():
        return {"present": False, "missing_terms": list(terms)}
    text = file.read_text(encoding="utf-8")
    missing = [term for term in terms if term not in text]
    return {"present": True, "missing_terms": missing}


def main() -> int:
    rev = subprocess.check_output(
        ["git", "-C", str(UPSTREAM), "rev-parse", "HEAD"], text=True
    ).strip()
    if rev != PIN:
        raise SystemExit(f"Unexpected upstream revision: {rev}")

    capabilities = {
        "storey_levels": require(
            "crates/newera-mcp/src/tools/levels.rs",
            ('"add"', '"select"', '"update"', '"delete"', "add_storey"),
        ),
        "stairs": require(
            "crates/newera-core/src/stairs.rs",
            ("StairShape", "Straight", "L", "U", "Spiral", "stair_risers", "blondel_going"),
        ),
        "stair_floor_openings": require(
            "crates/newera-core/src/levels.rs",
            ("stair_holes", "floor_shapes", "StairLayout"),
        ),
        "roof_geometry": require(
            "crates/newera-core/src/roof_gen.rs",
            ("RoofKind", "Hip", "Gable", "Shed", "generate_roof", "skylights"),
        ),
        "electrical": require(
            "crates/newera-mcp/src/tools/electrical.rs",
            ("circuits", "voltage", "route", "edit_electrical"),
        ),
        "plumbing": require(
            "crates/newera-mcp/src/tools/plumbing.rs",
            ("cold", "hot", "sewer", "vent", "route_pipe", "edit_plumbing"),
        ),
        "lighting": require(
            "crates/newera-mcp/src/tools/lighting.rs",
            ("room_lighting", "lux", "edit_lighting"),
        ),
        "shared_command_history": require(
            "crates/newera-core/src/lib.rs",
            ("pub use document", "pub use command", "pub mod ops"),
        ),
    }

    for capability, result in capabilities.items():
        if not result["present"] or result["missing_terms"]:
            raise SystemExit(f"Capability source check failed: {capability}: {result}")

    license_text = (UPSTREAM / "LICENSE-MIT").read_text(encoding="utf-8")
    apache_text = (UPSTREAM / "LICENSE-APACHE").read_text(encoding="utf-8")
    standards = (UPSTREAM / "docs" / "STANDARDS.md").read_text(encoding="utf-8")
    jurisdictions = (UPSTREAM / "docs" / "JURISDICTIONS.md").read_text(encoding="utf-8")
    if "MIT License" not in license_text or "Apache License" not in apache_text:
        raise SystemExit("Expected the upstream MIT OR Apache-2.0 dual license.")
    if "NBR 5410" not in standards or "The installation projects abroad" not in jurisdictions:
        raise SystemExit("Could not verify the documented jurisdiction/standards limitation.")

    receipt = {
        "candidate": "3D New Era AI",
        "repository": "https://github.com/3dneweraai/3d-new-era-ai",
        "revision": rev,
        "license": "MIT OR Apache-2.0",
        "mode": "source-scope inspection only; Rust core/MCP tests run in the next CI step",
        "gui_launched": False,
        "capabilities": capabilities,
        "limitations": [
            "Its published electrical/plumbing reference rules include Brazilian NBR standards.",
            "No Nigerian/UK/Eurocode compliance is inferred from the presence of MEP tools.",
            "Its standalone building-model project is not a drop-in backend for AutoCAD/Revit/FreeCAD/BIMCraft.",
            "Native application adapter and IFC interoperability must be evaluated separately.",
        ],
        "result": "SOURCE_SCOPE_PASS",
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "source-scope-receipt.json").write_text(
        json.dumps(receipt, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(receipt, indent=2))
    print("NEXTAI_3D_NEW_ERA_SOURCE_SCOPE=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
