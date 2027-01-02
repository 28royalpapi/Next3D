"""Fail-closed checks for the separate Phase 3 planning-supervision Kaggle path.

This gate validates planning records and the attached immutable planning dataset.
It deliberately does not require native execution receipts: those belong to the
separate native_execution_evidence training/release gate.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

PHASE2_DATASET_SLUG = "habeeblateef/nextai-phase2-final-adapter-verified-20261228"
PHASE3_DATASET_SLUG = "habeeblateef/nextai-phase3-planning-supervision-6000"
REQUIRED_SOURCES = [PHASE2_DATASET_SLUG, PHASE3_DATASET_SLUG]
EXPECTED_SPLITS = {"train": 2400, "validation": 298, "test": 298}
PLANNING_SCHEMA = "nextai.phase3.drawing-to-native-action-plan.v2"
AMATECT_ID = "amatect-virginia-farmhouse-drawing-set-v001-25page-pdf"
AMATECT_IMAGE_HASHES = {
    "f97bee32cef9c562186dbee668b740808d097320a69edb57134a4e543ac54cff",
    "5892ae853ffda7150adefe1a58593bfae76b9fb9283da7b9a0d1c73d72e7b2f7",
    "5a00e31affb2c0c0c5bfa4f5e7d403bd217179622a985d847ab44d73a6abe0384",
    "8e27e6094662828add94d13400080fa093246747e777f1078d3d804c027c35e5",
}
REQUIRED_AMATECT_LICENSE_DECISION = (
    "PROJECT_OWNER_CONDITIONALLY_APPROVED_PRIVATE_TRAINING_USE_CC_BY_SA_3_0"
)


def validate_kernel_dataset_bindings(
    kernel_metadata: dict[str, Any], notebook: dict[str, Any]
) -> list[str]:
    """Require the exact Phase 2 lineage plus the distinct Phase 3 planning dataset."""
    blockers: list[str] = []
    if kernel_metadata.get("dataset_sources") != REQUIRED_SOURCES:
        blockers.append("KERNEL_METADATA_MUST_ATTACH_PHASE2_AND_PHASE3_PLANNING_DATASETS_IN_ORDER")
    kaggle = notebook.get("metadata", {}).get("kaggle", {})
    expected_notebook_sources = [
        {"sourceId": slug, "sourceType": "dataset"} for slug in REQUIRED_SOURCES
    ]
    if kaggle.get("dataSources") != expected_notebook_sources:
        blockers.append("NOTEBOOK_METADATA_MUST_ATTACH_PHASE2_AND_PHASE3_PLANNING_DATASETS_IN_ORDER")
    if kernel_metadata.get("is_private") is not True:
        blockers.append("PHASE3_KERNEL_MUST_REMAIN_PRIVATE")
    if kernel_metadata.get("enable_gpu") is not True or kaggle.get("enableGpu") is not True:
        blockers.append("PHASE3_KERNEL_GPU_MUST_REMAIN_ENABLED")
    if kernel_metadata.get("machine_shape") != "NvidiaTeslaT4":
        blockers.append("PHASE3_KERNEL_MUST_REMAIN_ON_NVIDIA_TESLA_T4")
    return blockers


def planning_manifest_header_blockers(manifest: dict[str, Any]) -> list[str]:
    """Validate evidence-class and immutable split declarations before full verification."""
    blockers: list[str] = []
    if manifest.get("schema_version") != PLANNING_SCHEMA:
        blockers.append("PHASE3_PLANNING_MANIFEST_SCHEMA_MISMATCH")
    if manifest.get("evidence_class") != "planning_supervision":
        blockers.append("PHASE3_DATASET_EVIDENCE_CLASS_MUST_BE_PLANNING_SUPERVISION")
    if manifest.get("status") != "PASS":
        blockers.append("PHASE3_DATASET_MANIFEST_NOT_PASS")
    if manifest.get("full_training_coverage") is not True:
        blockers.append("PHASE3_DATASET_FULL_TRAINING_COVERAGE_FALSE")
    if manifest.get("split_counts") != EXPECTED_SPLITS:
        blockers.append("PHASE3_SPLIT_COUNTS_DO_NOT_MATCH_2400_298_298")
    if manifest.get("native_execution_claimed") is not False:
        blockers.append("PHASE3_PLANNING_DATASET_MUST_NOT_CLAIM_NATIVE_EXECUTION")
    if manifest.get("immutable") is not True:
        blockers.append("PHASE3_DATASET_MANIFEST_NOT_MARKED_IMMUTABLE")
    declared_hashes = manifest.get("source_split_sha256")
    if not isinstance(declared_hashes, dict) or set(declared_hashes) != set(EXPECTED_SPLITS):
        blockers.append("PHASE3_DATASET_SPLIT_HASH_DECLARATIONS_INCOMPLETE")
    else:
        for split, digest in declared_hashes.items():
            if not isinstance(digest, str) or len(digest) != 64 or any(
                char not in "0123456789abcdef" for char in digest.lower()
            ):
                blockers.append("PHASE3_DATASET_SPLIT_SHA256_INVALID_" + split.upper())
    return blockers


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def find_single_manifest(dataset_root: Path) -> tuple[Path | None, list[str]]:
    """Find exactly one manifest inside the downloaded Kaggle dataset."""
    candidates = sorted(dataset_root.rglob("dataset_manifest.json"))
    if len(candidates) != 1:
        return None, [
            "EXPECTED_EXACTLY_ONE_REVIEWED_PHASE3_DATASET_MANIFEST_IN_ATTACHED_DATASET; found "
            + str(len(candidates))
        ]
    return candidates[0], []


def validate_manifest_sidecars(manifest_path: Path) -> list[str]:
    blockers: list[str] = []
    digest_path = manifest_path.with_name("dataset_manifest.sha256")
    if not digest_path.is_file():
        return ["PHASE3_DATASET_MANIFEST_SHA256_SIDECAR_MISSING"]
    expected = digest_path.read_text(encoding="ascii").strip().lower()
    actual = sha256_file(manifest_path)
    if expected != actual:
        blockers.append("PHASE3_DATASET_MANIFEST_SHA256_MISMATCH")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for split in EXPECTED_SPLITS:
        split_path = manifest_path.parent / f"{split}.jsonl"
        if not split_path.is_file():
            blockers.append("PHASE3_SPLIT_FILE_MISSING_" + split.upper())
        elif manifest.get("source_split_sha256", {}).get(split) != sha256_file(split_path):
            blockers.append("PHASE3_SPLIT_SHA256_MISMATCH_" + split.upper())
    return blockers


def dataset_uses_amatect(dataset_root: Path) -> bool:
    """Only apply the Amatect-specific rights/review gate if the corpus uses it."""
    needles = {AMATECT_ID.encode("utf-8"), *(value.encode("ascii") for value in AMATECT_IMAGE_HASHES)}
    for split in EXPECTED_SPLITS:
        path = dataset_root / f"{split}.jsonl"
        if not path.is_file():
            continue
        with path.open("rb") as stream:
            for line in stream:
                lowered = line.lower()
                if any(needle.lower() in lowered for needle in needles):
                    return True
    return False


def amatect_rights_blockers(
    dataset_root: Path, registry_path: Path, review_queue_path: Path
) -> tuple[bool, list[str], dict[str, Any]]:
    """Require the candidate's conditional licence and human approval only when used."""
    used = dataset_uses_amatect(dataset_root)
    if not used:
        return False, [], {"included_in_phase3_corpus": False}
    blockers: list[str] = []
    info: dict[str, Any] = {"included_in_phase3_corpus": True}
    if not registry_path.is_file():
        return True, ["AMATECT_REFERENCE_INCLUDED_BUT_SOURCE_REGISTRY_MISSING"], info
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    candidate = next(
        (item for item in registry.get("candidates", []) if item.get("id") == AMATECT_ID),
        None,
    )
    if candidate is None:
        blockers.append("AMATECT_REFERENCE_INCLUDED_BUT_SOURCE_REGISTRY_ENTRY_MISSING")
    else:
        info.update({
            "license": candidate.get("licence"),
            "license_compatibility_status": candidate.get("license_compatibility_status"),
            "positive_training_eligible": candidate.get("positive_training_eligible"),
        })
        if candidate.get("license_compatibility_status") != REQUIRED_AMATECT_LICENSE_DECISION:
            blockers.append("AMATECT_CC_BY_SA_3_0_PRIVATE_TRAINING_USE_NOT_APPROVED")
        if candidate.get("positive_training_eligible") is not True:
            blockers.append("AMATECT_REFERENCE_NOT_MARKED_POSITIVE_TRAINING_ELIGIBLE")
    if not review_queue_path.is_file():
        blockers.append("AMATECT_FOUR_HOST_REVIEW_QUEUE_MISSING")
    else:
        queue = json.loads(review_queue_path.read_text(encoding="utf-8"))
        info["review_status"] = queue.get("status")
        if queue.get("status") != "HUMAN_REVIEWED_APPROVED":
            blockers.append("AMATECT_FOUR_HOST_PLANS_AND_COORDINATE_SEMANTIC_MAPPING_NOT_HUMAN_APPROVED")
    return True, blockers, info
