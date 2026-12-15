#!/usr/bin/env python3
"""Apply NextAI's audited PlanScript connectivity patch and build the pinned engine."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "research" / "vendor" / "planscript"
PATCH = ROOT / "research" / "patches" / "planscript-connectivity-fallback.patch"


def run(args: list[str], *, cwd: Path, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, cwd=cwd, text=True, capture_output=True, check=False)
    if check and result.returncode:
        raise RuntimeError(
            f"Command failed: {' '.join(args)}\n{result.stdout[-4000:]}\n{result.stderr[-4000:]}"
        )
    return result


def main() -> int:
    if not SOURCE.is_dir() or not (SOURCE / "package.json").is_file():
        raise SystemExit("Pinned PlanScript submodule is not checked out.")
    if not PATCH.is_file():
        raise SystemExit("NextAI PlanScript connectivity patch is missing.")
    git = shutil.which("git")
    npm = shutil.which("npm")
    if not git or not npm:
        raise SystemExit("Both Git and npm are required to build the pinned PlanScript engine.")

    forward = run([git, "apply", "--check", str(PATCH)], cwd=SOURCE, check=False)
    if forward.returncode == 0:
        run([git, "apply", str(PATCH)], cwd=SOURCE)
        print("NEXTAI_PLANSCRIPT_CONNECTIVITY_PATCH=APPLIED")
    else:
        reverse = run([git, "apply", "--reverse", "--check", str(PATCH)], cwd=SOURCE, check=False)
        if reverse.returncode != 0:
            raise SystemExit(
                "The pinned PlanScript source no longer matches the audited NextAI patch. "
                "Do not silently skip the patch; review upstream changes and update the patch."
            )
        print("NEXTAI_PLANSCRIPT_CONNECTIVITY_PATCH=ALREADY_APPLIED")

    run([npm, "ci"], cwd=SOURCE)
    run([npm, "run", "build"], cwd=SOURCE)
    if not (SOURCE / "dist" / "index.js").is_file():
        raise SystemExit("PlanScript build completed without the expected dist/index.js.")
    print("NEXTAI_PLANSCRIPT_BUILD=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
