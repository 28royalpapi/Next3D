#!/usr/bin/env python3
"""No-submission Kaggle visibility and integrity preflight for architecture-only Phase 3."""
from __future__ import annotations
import hashlib, json, os, sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

DATASET_SLUG = "habeeblateef/nextai-phase3-architecture-operator-6000"
EXPECTED_COUNTS = {"train": 2400, "validation": 300, "test": 300}
EXPECTED_GROUPS = {"train": 600, "validation": 75, "test": 75}
OPERATOR_DIR = Path(__file__).resolve().parent

def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()

def private_dataset_is_visible(token: str) -> bool:
    query = urlencode({"group":"myPrivate","user":"habeeblateef","search":DATASET_SLUG.rsplit("/",1)[1],"page":1})
    request = Request("https://www.kaggle.com/api/v1/datasets/list?" + query, headers={
        "Authorization":"Bearer " + token, "Accept":"application/json",
        "User-Agent":"NextAI-Architecture-Phase3-Preflight/1.0",
    })
    with urlopen(request, timeout=45) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return DATASET_SLUG.lower() in json.dumps(payload, ensure_ascii=False).lower()

def main() -> int:
    blockers, inspected = [], []
    token = os.environ.get("KAGGLE_API_TOKEN", "")
    auth_outcome = os.environ.get("KAGGLE_AUTH_STEP_OUTCOME", "not_checked")
    private_visible = downloaded = False
    dataset_root = None
    profile_path = OPERATOR_DIR / "architecture_operator_profile.v1.json"
    register_path = OPERATOR_DIR / "architecture_reference_source_register.v1.json"
    profile_sha, register_sha = sha256_file(profile_path), sha256_file(register_path)
    register = json.loads(register_path.read_text(encoding="utf-8"))
    approved_sources = [
        item for item in register.get("sources", [])
        if item.get("admission_status") == "APPROVED_FOR_TRAINING"
        and item.get("training_allowed") is True
        and item.get("approved_license_spdx")
        and isinstance(item.get("approved_source_files"), list)
        and item.get("approved_source_files")
    ]
    if not approved_sources:
        blockers.append("NO_SOURCE_FILES_HAVE_EXPLICIT_TRAINING_APPROVAL")
    if auth_outcome != "success":
        blockers.append("KAGGLE_ACCOUNT_AUTHENTICATION_NOT_VERIFIED")
    if not token:
        blockers.append("KAGGLE_API_TOKEN_MISSING")
    elif auth_outcome == "success":
        try:
            private_visible = private_dataset_is_visible(token)
            if not private_visible:
                blockers.append("ARCHITECTURE_PHASE3_DATASET_NOT_FOUND_IN_MYPRIVATE")
        except Exception as exc:
            blockers.append("KAGGLE_PRIVATE_DATASET_LIST_FAILED: " + str(exc))
    if private_visible:
        try:
            import kagglehub
            dataset_root = Path(kagglehub.dataset_download(DATASET_SLUG)).resolve()
            downloaded = dataset_root.is_dir()
            if not downloaded:
                blockers.append("KAGGLE_DATASET_DOWNLOAD_DID_NOT_RETURN_DIRECTORY")
        except Exception as exc:
            blockers.append("KAGGLE_DATASET_DOWNLOAD_FAILED: " + str(exc))
    if downloaded and dataset_root is not None:
        try:
            sys.path.insert(0, str(OPERATOR_DIR))
            from architecture_operator_dataset import validate_architecture_operator_dataset
            summary = validate_architecture_operator_dataset(dataset_root, require_full_training_coverage=True, require_passing_manifest=True)
            manifest_path = dataset_root / "dataset_manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest.get("split_counts") != EXPECTED_COUNTS: blockers.append("ARCHITECTURE_SPLIT_COUNTS_MISMATCH")
            if manifest.get("group_counts") != EXPECTED_GROUPS: blockers.append("ARCHITECTURE_BUILDING_GROUP_COUNTS_MISMATCH")
            if manifest.get("architecture_profile_sha256") != profile_sha: blockers.append("ARCHITECTURE_PROFILE_SHA256_MISMATCH")
            if manifest.get("source_register_sha256") != register_sha: blockers.append("ARCHITECTURE_SOURCE_REGISTER_SHA256_MISMATCH")
            inspected.append({
                "dataset_root":str(dataset_root), "manifest_sha256":sha256_file(manifest_path),
                "source_register_sha256":summary["source_rights_register_sha256"],
                "architecture_profile_sha256":summary["architecture_profile_sha256"],
                "validation":summary,
            })
        except Exception as exc:
            blockers.append("ARCHITECTURE_DATASET_VALIDATION_FAILED: " + str(exc))
    receipt = {
        "schema_version":"nextai.phase3.architecture-only-kaggle-preflight-receipt.v1",
        "created_at_utc":datetime.now(timezone.utc).isoformat(),
        "github_commit":os.environ.get("GITHUB_SHA"),
        "status":"BLOCKED" if blockers else "PASS",
        "training_submission_allowed":not blockers,
        "preflight_only_no_submission":True,"kernel_push_attempted":False,"gpu_training_started":False,
        "kaggle_auth_step_outcome":auth_outcome,"dataset_slug":DATASET_SLUG,
        "dataset_private_list_verified":private_visible,"dataset_downloaded":downloaded,
        "expected_additional_optimizer_steps":6000,"expected_cumulative_optimizer_steps":22000,
        "expected_split_counts":EXPECTED_COUNTS,"expected_building_group_counts":EXPECTED_GROUPS,
        "architecture_profile_sha256":profile_sha,"source_register_sha256":register_sha,
        "approved_source_count":len(approved_sources),"inspected":inspected,"blockers":blockers,
        "decision":"This is a no-submission check. It never submits a Kaggle kernel or starts GPU work.",
    }
    Path("phase3-architecture-kaggle-preflight-receipt.json").write_text(json.dumps(receipt,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(json.dumps(receipt,indent=2,ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
