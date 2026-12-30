# NextAI Codex handoff — 2026-12-30

> This is a continuity checkpoint, not a live dashboard. Before relying on any status below, fetch PR #25, its current head SHA and the exact-head GitHub Actions checks. Do not infer that a check on an older SHA also verifies the current head.

## Active source of truth

- Repository: https://github.com/28royalpapi/Next3D
- Pull request: https://github.com/28royalpapi/Next3D/pull/25
- PR title: Phase 3: separate drawing-to-action-plan training from native execution acceptance
- Working branch: `nextai-phase3-action-planning-20261228`
- Last observed PR head: `c2c2c47790de8f11f7ea569dc3d8175f99468342`
- PR state: open, draft. Do not merge or mark ready for review until its gates are deliberately accepted.
- Root project instructions: `AGENTS.md`

## What changed in this work session

The following commits were added to the PR branch:

| Commit | Change |
|---|---|
| `bae0d66a29f6a2116f5bbb043e0e8dcc24aced5d` | Fix Windows compiler ambiguity by using `System.IO.Path.Combine` for the persistence receipt path. |
| `6e7a69481502fcf99210a1d640cc08e22c68884e` | Correct the manifest-builder test fixture: remove its pre-existing placeholder manifest before testing the write-once builder's fail-closed behaviour. Production immutability was not weakened. |
| `5392fbd93b6026547f50b2580ebefb4ed8eb6e56` | Align BIMCraft workspace tests with the live MCP `tools/list` input schema, schema hashing and approval-gated desktop selection/read-back contract; update the obsolete project-change error assertion. |
| `514636a919988c30c6a7b2205f4d31d7aaf7bd61` | Remove a redundant stale AutoCAD primitive-solid assertion that expected a non-existent standalone switch token rather than the real typed registration and dispatch. |
| `ab5e883760824571a3a4a1f33fdb95a02f3e70b1` | Add this repository-level Codex working policy as `AGENTS.md`. |
| `c2c2c47790de8f11f7ea569dc3d8175f99468342` | Remove an equivalent stale Revit primitive-solid assertion; the typed registration and dispatch are already explicitly tested. |

## CI observations and evidence boundaries

### Last observed CI before the latest test-only change

On commit `5392fbd...`, the planning-supervision workflow passed:
https://github.com/28royalpapi/Next3D/actions/runs/52714427815

The native connector workflow failed on:
- the Windows compiler error `CS0104` for ambiguous `Path` in `MainWindow.xaml.cs`;
- stale BIMCraft assertions.

Those were corrected in later commits.

On the later commit `ab5e883...`, the native connector workflow still reported a stale Revit test assertion. The redundant Revit assertion was removed in the subsequent commit `c2c2c477...`. **The result on the current PR head must be checked; this fix has not yet been confirmed by a completed exact-head run in this checkpoint.**

The Windows compilation job was still in progress on the observed `ab5e883...` workflow. Do not infer its final result. Recheck the latest Windows job on the current PR head.

### Kaggle Phase 3 preflight — do not confuse workflow success with gate PASS

Observed preflight run:
https://github.com/28royalpapi/Next3D/actions/runs/52714706256

The workflow completed and uploaded a receipt, but the receipt's own status is **`BLOCKED`** and `training_submission_allowed=false`. The Kaggle authentication step passed. The private T4 kernel push was not attempted and GPU training did not start.

The receipt reported these blockers:
1. No reviewed Phase 3 dataset manifest exists (`EXPECTED_EXACTLY_ONE_REVIEWED_PHASE3_DATASET_MANIFEST; found 0`).
2. The Phase 3 Kaggle dataset has not been published or attached.
3. The full reviewed 2,400 train / 298 validation / 298 test corpus is not present in the submission checkout.
4. The Amatect four-host plans and coordinate-semantic mapping have not received human approval.
5. No complete controlled reference group has been admitted.
6. No positive native training records have been admitted.
7. The same-building eight-sheet coordinated MEP package is incomplete.

The current training contract recorded by preflight is 6,000 additional Phase 3 optimizer updates, with a 22,000 cumulative target after its verified Phase 2 lineage. Preserve the Phase 2 lineage and the exact 6,000-step Phase 3 guard. Do not push or use T4 until every corpus, rights, review, manifest and Kaggle input-source gate passes.

The preflight also recorded that the Amatect farmhouse source is only conditionally cleared for architecture planning review, and is not yet eligible as a positive training record. Preserve the project's explicit licensing and human-review requirements.

## Product status — do not overclaim

- NextAI's shared native geometry snapshot and WPF plan/axonometric projection exist in source. Some hosts provide richer native geometry than others; the viewport is not yet an embedded native host viewport or a fully shaded GPU solid modeller.
- AutoCAD, Revit and FreeCAD selection routes are implemented in code. BIMCraft now uses its desktop-connected MCP `desktop_show` route with explicit user permission and returned selection/active-view read-back; `select_by_id` alone is not GUI selection.
- Code-level selection routing and geometry persistence acceptance tooling do not prove real installed-application save/close/reopen acceptance. Capture actual evidence separately for AutoCAD, Revit, FreeCAD and BIMCraft.
- Revit's source contains native 3D stair creation paths, including straight and dog-leg runs/landings, but it still requires host-version compilation and real project execution/verification. Do not mark native stair acceptance complete from source tests alone.
- Revit exposes typed native MEP segment/route operations in code. BIMCraft has live command discovery and locally versioned MEP contracts. Cross-storey routing, coordination, clash handling and engineering validation remain separate acceptance tasks.
- Windows standalone package and native connector workflows must remain a primary product track. Do not let Kaggle preparation replace Windows app execution, four-host acceptance, user experience, installation and release work.
- Keep the local reasoning path useful/offline. External reasoning is optional and must feed the same structured action/approval/execution contract; it must not be treated as the drawing engine.

## Next tasks, in priority order

1. Fetch current PR #25 head and exact-head checks; verify whether the `Path` compiler fix and corrected AutoCAD/Revit/BIMCraft tests are now green. Diagnose only the actual remaining failures.
2. Complete Windows desktop + MCP CI. Keep warnings visible and fix meaningful warnings when they signal nullable identity/session risks.
3. Continue real four-host native acceptance: launch the actual host, capture geometry, select an exact object, create/edit, verify object IDs and geometry, undo, save, close, reopen, and compare persistent native geometry. Record versioned receipts per host. Do not substitute mocks/source assertions.
4. Complete the native multi-storey stair capability and MEP coordination: actual 3D stair objects and connected multi-floor services, with read-back and clash/clearance checks.
5. Assemble and independently review the full architecture and coordinated MEP reference groups, including sheet completeness and four-host action plans. Resolve licensing/rights and human sign-off before admitting examples.
6. Produce the exact 2,400 / 298 / 298 corpus, write-once immutable manifest and SHA-256 sidecar; run the independent verifier from a clean immutable package.
7. Publish/attach the Phase 3 Kaggle dataset, get a preflight receipt with `status=PASS` and `training_submission_allowed=true`, then push the private T4 kernel. Confirm the real submission receipt before claiming training has started.
8. Preserve the resulting training logs/checkpoints and evaluate the 6,000 additional updates against held-out tests. Do not conflate planning-supervision quality with native application competence.

## Starting prompt for a fresh Codex chat

```text
Continue Next3D / NextAI on PR #25 in the existing repository and branch. First read AGENTS.md and docs/next-ai/CODEX_HANDOFF.md. Then fetch the live PR head, inspect the current Git/worktree state and query exact-head GitHub Actions checks. The handoff is a checkpoint, not live truth.

Keep BOTH tracks active: (1) Windows standalone NextAI product and real native AutoCAD/Revit/FreeCAD/BIMCraft execution/acceptance; (2) Phase 3 Kaggle corpus, manifest and 6,000-step training. Do not merge PR #25 or submit Kaggle training until the applicable gates pass.

Start with the latest actual CI failure, inspect the implementation and test, fix the underlying issue without weakening approval, schema, document/session identity, immutable-manifest, licensing, review or native-receipt safeguards. Run the relevant tests, inspect the resulting CI and update docs/next-ai/CODEX_HANDOFF.md with the new head SHA, exact run links, results and remaining blockers. Never report source assertions as installed-host acceptance or a successful workflow as a PASS dataset receipt.
```

## Session closeout rule

Every Codex session that changes code must update this file with the latest SHA, commits, checks, evidence and unresolved blockers. A new Codex conversation should be able to resume from this repository state without depending on the old conversation transcript.

## Addendum — 30 December 2026, later native-contract regression pass

This addendum supersedes any older "latest code/test SHA" in the earlier checkpoint sections above.

- Latest implementation/test change at time of this addendum: `75ef991cbad6b56abdee1763fc65a916fce60773`.
- This change updates `tests/nextai/test_phase3_mechanical_native_tools.py` so AutoCAD assertions match the actual live typed registration and receipt-based undo path.
- Preceding fixes on this branch also corrected stale assertions in AutoCAD primitive-solid, Revit primitive-solid, Revit solid-feature undo, AutoCAD solid-feature undo tests and the Windows Path ambiguity.
- The native contract workflow on earlier commits exposed sequential obsolete source-text assertions. The last observed failure before the 75ef991 rerun was the AutoCAD mechanical tool assertion; it has been corrected. Do not claim the current native workflow passed until the latest exact-PR-head job completes.

### Exact-head runs at the time of this addendum

On `75ef991...`, latest observed GitHub Actions run IDs were:
- Native connector contract: https://github.com/28royalpapi/Next3D/actions/runs/52715157330
  - Windows desktop + AutoCAD/Revit compile job: queued (job 163146824497)
  - Typed host action handoff + FreeCAD syntax job: queued (job 163146825036)
- Planning-supervision: https://github.com/28royalpapi/Next3D/actions/runs/52715157333
  - job 163146824327 queued
- Kaggle no-submission preflight: https://github.com/28royalpapi/Next3D/actions/runs/52715157314
  - job 163147099771 queued
- Source audit and view workflows were also queued or in progress.

These are status-at-checkpoint observations only. Re-query the live PR and exact-head Actions jobs before continuing.

### Kaggle preflight semantics

The last completed preflight receipt available to this checkpoint (run 52714706256) had `status=BLOCKED`, `training_submission_allowed=false`, Kaggle authentication passed, and no kernel push or GPU training. The seven blockers listed in the main checkpoint remain the exact known data/rights/review blockers unless the newer queued receipt says otherwise.

### Continue from here

The current next action is to inspect the completed native connector run on the current PR head; fix any real remaining source/test failure, not another guess from old logs. Then inspect the Windows compile result and Kaggle receipt. Keep both delivery tracks active. Continue actual host acceptance and the reviewed corpus work after CI. Do not merge or mark PR #25 ready from this checkpoint.
