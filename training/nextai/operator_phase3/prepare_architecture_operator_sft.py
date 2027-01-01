#!/usr/bin/env python3
"""Prepare image-conditioned architecture-only Phase 3 SFT from a reviewed corpus."""
from __future__ import annotations
import argparse
import json
from pathlib import Path

from architecture_operator_dataset import validate_architecture_operator_dataset
from prepare_architecture_operator_sft_impl import prepare_dataset as prepare_planning_sft


def prepare_architecture_sft(source_root: Path, output_root: Path) -> dict:
    source_root = source_root.resolve()
    summary = validate_architecture_operator_dataset(source_root, require_full_training_coverage=True)
    result = prepare_planning_sft(
        source_root,
        output_root,
        require_full_training_coverage=False,
    )
    manifest_path = output_root / "dataset_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("Prepared SFT dataset manifest is missing")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["architecture_only"] = True
    manifest["architecture_profile_schema"] = "nextai.phase3.architecture-operator-profile.v1"
    manifest["architecture_only"] = True
    manifest["task_family"] = "architectural_plan_interpretation"
    manifest["excluded_task_families"] = [
        "coordinated_mep_plan_interpretation",
        "mechanical_part_assembly_interpretation",
        "structural_design_orchestration",
    ]
    manifest["structural_request_contract_embedded_in_user_context"] = False
    manifest["structural_rows_are_request_only"] = False
    manifest["architecture_profile_sha256"] = summary["architecture_profile_sha256"]
    manifest["source_rights_register_sha256"] = summary["source_rights_register_sha256"]
    manifest["architecture_source_validation"] = summary
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    sidecar = output_root / "dataset_manifest.sha256"
    import hashlib
    sidecar.write_text(hashlib.sha256(manifest_path.read_bytes()).hexdigest() + "\n", encoding="ascii")
    return {"status": "PASS", "source_validation": summary, "sft": result,
            "sft_manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-data-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare_architecture_sft(args.source_data_dir, args.output_dir),
                     indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
