#!/usr/bin/env python3
"""Apply the audited one-line NextAI connectivity fix to pinned PlanScript and build it.

Upstream revision: 6b0a0c08ec4e58ac8001681833fd03546cd144ab.
The upstream corridor generator already analyses disconnected room groups and
returns None when no corridor is required. Its caller incorrectly skipped that
analysis whenever a foyer/stairwell existed. This script changes only that
guard; it does not weaken overlap, door-access or reachability validation.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "research" / "vendor" / "planscript"
SOLVER = SOURCE / "src" / "solver" / "index.ts"
UPSTREAM_REVISION = "6b0a0c08ec4e58ac8001681833fd03546cd144ab"
OLD_GUARD = "      if (enableCorridor && !hasCirculationRooms) {"
NEW_GUARD = "      if (enableCorridor) {"


def run(args: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, cwd=cwd, text=True, capture_output=True, check=False)
    if result.returncode:
        raise RuntimeError(
            f"Command failed: {' '.join(args)}\\n"
            f"{result.stdout[-4000:]}\\n{result.stderr[-4000:]}"
        )
    return result


def patch_corridor_fallback() -> None:
    if not SOLVER.is_file():
        raise SystemExit(f"Pinned PlanScript solver source is missing: {SOLVER}")
    source = SOLVER.read_text(encoding="utf-8")
    old_count = source.count(OLD_GUARD)
    new_count = source.count(NEW_GUARD)
    if old_count == 1:
        SOLVER.write_text(source.replace(OLD_GUARD, NEW_GUARD, 1), encoding="utf-8")
        print(f"NEXTAI_PLANSCRIPT_CONNECTIVITY_PATCH=APPLIED:{UPSTREAM_REVISION}")
    elif old_count == 0 and new_count >= 1:
        print(f"NEXTAI_PLANSCRIPT_CONNECTIVITY_PATCH=ALREADY_APPLIED:{UPSTREAM_REVISION}")
    else:
        raise SystemExit(
            "Pinned PlanScript source did not match the audited corridor call-site. "
            f"Expected exactly one old guard; found {old_count}. No source was changed."
        )


def main() -> int:
    if not SOURCE.is_dir() or not (SOURCE / "package.json").is_file():
        raise SystemExit("Pinned PlanScript submodule is not checked out.")
    npm = shutil.which("npm")
    if not npm:
        raise SystemExit("npm is required to build the pinned PlanScript engine.")
    patch_corridor_fallback()
    run([npm, "ci"], cwd=SOURCE)
    run([npm, "run", "build"], cwd=SOURCE)
    if not (SOURCE / "dist" / "index.js").is_file():
        raise SystemExit("PlanScript build completed without the expected dist/index.js.")
    print("NEXTAI_PLANSCRIPT_BUILD=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
