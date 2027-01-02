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

## Addendum — 30 December 2026, workflow repair and Revit MEP regression correction

This is the newest session checkpoint. Re-fetch PR #25 and exact-head checks before treating statuses as current.

### Current branch and commits

- Branch: `nextai-phase3-action-planning-20261228`
- PR #25 remains open and draft; not merged.
- Latest observed branch/PR head at checkpoint: `19390d0ed8d82275d656f90b7844d71a3fe399d3`.
- `e8737d56ba727d132ca9d4a9234242277cc26f8c`: repaired the native connector workflow file by removing 149 orphaned lines appended after the completed Revit compile step. The earlier run on `b0e462a...` had a workflow-level failure with zero jobs; the workflow file ended with a stray root-level `-or` and a duplicated tail of a PowerShell block. This was a workflow syntax/structure defect, not a compiler or test failure.
- `59f7cd373fac8e9f5746410dbd0d78e819989252`: corrected stale Revit native MEP regression assertions. The old tests expected pre-refactor `route_kind is ...` strings and searched for the embedded JSON schema inside the C# route method rather than in the separately declared `mepRouteSchema`.
- `19390d0ed8d82275d656f90b7844d71a3fe399d3`: added a structural regression test that parses the actual embedded Revit route schema and verifies per-segment Level ElementId array type, numeric-string pattern, 1–49 capacity and optionality.

### CI evidence

- The broken workflow run on `b0e462a...` was https://github.com/28royalpapi/Next3D/actions/runs/52722817530. It failed before creating jobs (zero jobs), which led to the orphaned-tail diagnosis.
- The workflow repair on `e8737d5...` triggered https://github.com/28royalpapi/Next3D/actions/runs/52723155859 and another overlapping run https://github.com/28royalpapi/Next3D/actions/runs/52723161434. A subsequent Revit MEP test failure was observed in run 52723161434, job 163173769159. Its two stale assertions were corrected in commit 59f7cd3.
- The 59f7cd3 native connector run 52723260524 was cancelled by newer concurrent branch activity before it could validate the fix. Do not call that test fix green.
- Latest native connector run for head 19390d0: https://github.com/28royalpapi/Next3D/actions/runs/52723316026
  - Windows desktop + AutoCAD/Revit compile job 163174335791 was in progress at checkpoint.
  - Typed host action handoff + FreeCAD adapter syntax job 163174336521 was queued at checkpoint.
- Latest other exact-head check results should be re-fetched. Some concurrent workflow runs on prior heads completed, but they do not certify the current head.

### Kaggle and corpus

- The completed Kaggle preflight on `b0e462a...` (run 52722827066) and later `e8737d5...` (run 52723161318) both completed as GitHub Actions successes but emitted a **BLOCKED** receipt. Kaggle account authentication passed; no Phase 3 kernel push was attempted and no GPU training started.
- The known receipt blockers remain: no reviewed immutable 2,400/298/298 manifest and SHA sidecar; no published/attached Phase 3 dataset; no full reviewed corpus in the submission checkout; no human-approved complete four-host action-plan/reference group; no positive native execution records; and no complete same-building eight-sheet coordinated MEP package.
- The reference inventory still labels the bundle `PARTIAL_USER_APPROVED_SOURCE_PREVIEWS_TRACKED_FULL_NATIVE_TRAINING_BUNDLE_BLOCKED`. Four approved Innerscene PNG previews are reference inputs, not positive native training traces. The original source bytes are not yet materialized for those previews.
- The buildingSMART Duplex source audit found useful architecture and plumbing/electrical-device/heating candidates but no IFC system/port relationships, no adequate ventilation coverage, and no connected service graph. It remains ineligible as a complete coordinated eight-sheet MEP package.
- BIMpedia Clinic has hash-verified, same-building architecture/structure/heating/supply-air IFC splits and shared storey identities, but no electrical or sanitary/domestic-water plumbing. It is a verified partial package only, not the complete MEP reference.
- Autodesk Snowdon Towers is the strongest technical candidate for complete four-discipline same-building coverage, but training/redistribution rights are not established. Do not materialize/admit it for training until rights are confirmed. VTT BIM4LCA is an open-licence candidate but plumbing completeness is not established; do not relabel sprinkler/HVAC as plumbing.

### Next actions

1. Inspect run 52723316026 and its jobs/logs on the latest head. Confirm whether the Revit test correction and workflow structure now pass. Fix actual new failures only.
2. Confirm Windows desktop, AutoCAD 2027 and Revit version-matrix builds. A Windows job still running is not a pass.
3. Continue source review on the active audit workflows, but preserve source licensing, same-building identity, discipline completeness and human review. Do not promote partial IFC projections to full coordinated MEP records.
4. Continue real four-host application acceptance separately from CI: actual app launch, native create/edit/select/undo, save-close-reopen and geometry/identity read-back.
5. Keep Kaggle preflight fail-closed. Do not submit or consume T4 until a full reviewed dataset and independently verified immutable manifest exist.
6. Investigate the preflight workflow's permanent blocker conditions before the final dataset arrives: the current receipt generator unconditionally appends some missing-dataset and incomplete-MEP blockers. Replace those with evidence-based checks when the corresponding evidence sources are available; do not merely delete the blockers or mark the dataset as ready.

## Addendum — 30 December 2026, Windows MCP smoke correction

- Latest code branch head at this checkpoint: `7ad4ed6ab718cdcedbca810ca12641ce410db8e5`.
- `19390d0...` corrected Revit MEP source-contract tests and added a structural JSON-schema test for `segment_level_ids`. The native connector's Python/FreeCAD contract job passed on this code in run https://github.com/28royalpapi/Next3D/actions/runs/52723316026 (job 163174336521).
- The Windows job on that run passed the standalone desktop build and local MCP server build, then failed in the PowerShell MCP smoke step at the AutoCAD MEP smoke setup. The failure was a PowerShell parser error at the inline JSON schema assignment around the AutoCAD MEP smoke block; AutoCAD/Revit adapter compilation steps were skipped as a result.
- `7ad4ed6...` changes the AutoCAD MEP smoke setup to construct the JSON schema and JSON-RPC messages from PowerShell hashtables piped through `ConvertTo-Json`, avoiding fragile escaped JSON literals.
- Latest native connector run on `7ad4ed6...`: https://github.com/28royalpapi/Next3D/actions/runs/52723559237
  - Typed host action handoff + FreeCAD adapter syntax job 163175094313: **success**.
  - Windows NextAI desktop + AutoCAD/Revit adapter compilation job 163175094747: queued/in progress at checkpoint; no result yet.
- Latest observed PR head at checkpoint: `7ad4ed6...`. The handoff update itself is a documentation-only commit and does not certify a newer code build.
- Kaggle remains blocked. The most recent completed receipt on the immediately preceding source head still reports `status=BLOCKED`, `training_submission_allowed=false`, Kaggle authentication passed, and no kernel push/GPU training. The full 2,400/298/298 corpus, manifest, and complete reviewed same-building MEP package remain missing.
- No installed-host GUI acceptance or four-host save/close/reopen evidence has been produced by these CI runs.


## Addendum — 30 December 2026, Phase 3 binding, CI diagnostics and source audit

### Checkpoint identity

- Active PR: [#25](https://github.com/28royalpapi/Next3D/pull/25), still **open and draft**; do not merge or mark ready.
- Branch: `nextai-phase3-action-planning-20261228`.
- Source-code checkpoint before this handoff-only commit: `a0c92b075370a233c471fae2256c91e1ca67675f`.
- PR base: `nextai-native-connectors-20261228`.
- This execution environment has no local clone/worktree mounted. The branch ref and files were inspected through GitHub; changes were committed to the remote PR branch using guarded Git object/ref updates. No local `git status` or local branch state is claimed.

### Windows standalone workspace and native connector

- The original Windows/MCP smoke failure was traced to a fixture mismatch: the AutoCAD MEP preflight received an architecture-only building intent, so the planner correctly returned `mep.status = not_requested`. The smoke test incorrectly expected the MEP-specific no-builder status.
- Commit `a9a3737818f5a831efaac334d8bf4d1ca3788ba2` now constructs a dedicated AutoCAD MEP smoke intent that explicitly requests architectural, electrical, mechanical and plumbing services. It asserts that `autocad.inspect_mep` remains `read_only=true`, unavailable as a builder, and produces no execution units when the exact `autocad.create_mep_schematic` capability is absent. The production planner, explicit approval path, execution receipt requirements and fail-closed checks were not relaxed.
- The newer AutoCAD selection implementation parses the hexadecimal handle to a `long` with `NumberStyles.HexNumber` and `CultureInfo.InvariantCulture`, constructs the SDK `Handle(numericHandle)`, resolves the object ID, then reads the entity and rejects missing, invalid, null or erased objects before selecting it. Commit `a0c92b075370a233c471fae2256c91e1ca67675f` aligns the regression assertion with the implementation's `handleText.All(Uri.IsHexDigit)` validation and preserves the numeric parse and object-resolution checks.- The stale AutoCAD handle test was observed failing on the earlier push run [52728970831](https://github.com/28royalpapi/Next3D/actions/runs/52728970831), where the test still expected `Regex.IsMatch` after the implementation had moved to `Uri.IsHexDigit`. Do not treat that predecessor run as current-head evidence.
- On source checkpoint `a0c92b0...`, the typed host action handoff / FreeCAD contract job passed in PR run [52729153721](https://github.com/28royalpapi/Next3D/actions/runs/52729153721) (job 163193964481). The Windows job 163193964973 was queued at the last inspection. The overlapping push run [52729147627](https://github.com/28royalpapi/Next3D/actions/runs/52729147627) had the typed host/FreeCAD job 163193947821 passing while the Windows desktop/shared gateway build in job 163193948387 was still in progress. The MCP stdio smoke and pinned AutoCAD/Revit adapter compile steps had not yet completed on this checkpoint. Recheck exact-head Actions before relying on these states.

### Phase 3 dataset and Kaggle preflight

- The Phase 3 notebook and `kernel-metadata.json` now declare two distinct inputs in order: the verified Phase 2 adapter dataset and `habeeblateef/nextai-phase3-planning-supervision-6000`. The preflight checks both notebook and kernel metadata bindings; a Phase-2-only attachment is rejected.
- `training/nextai/operator_phase3/phase3_kaggle_preflight.py` separates planning-supervision from native-execution evidence. It checks the exact source bindings, private/T4 metadata, planning evidence class, immutable manifest, exact 2,400 / 298 / 298 split budget, one-manifest rule, manifest SHA sidecar and split-file hashes. Amatect rights/review checks apply when those records are actually present in the corpus; a planning dataset does not need fabricated native receipts.
- The Kaggle workflow runs the planning-gate unit tests, checks authenticated visibility in Kaggle's `myPrivate` dataset listing before download, downloads only after that check, then runs the independent source/manifest validator and uploads a receipt. It is a **preflight only** and never submits the kernel or starts training.
- Push preflight [52729001452](https://github.com/28royalpapi/Next3D/actions/runs/52729001452) completed successfully as a workflow on source head `b165fe5...`; its actual artifact receipt (artifact 18232251261) is **BLOCKED**:
  - Kaggle authentication: PASS.
  - Phase 3 private dataset listing: not found; dataset download: not performed.
  - No manifest was inspected.
  - `training_submission_allowed=false`, `training_kernel_push_attempted=false`, `gpu_training_started=false`.
  - Blocking reasons: `PHASE3_DATASET_NOT_FOUND_IN_KAGGLE_MYPRIVATE_LIST` and `PHASE3_DATASET_NOT_VERIFIED_AS_PUBLISHED_AND_PRIVATE`.
  - Target remains 6,000 Phase 3 planning steps and 22,000 cumulative optimizer steps including prior verified lineage. This receipt is not evidence that training ran.
- The planning-supervision validator completed all tests successfully on the preceding source checkpoint in run [52729007732](https://github.com/28royalpapi/Next3D/actions/runs/52729007732). The exact `a0c92b0...` planning and Kaggle PR runs were queued/in progress at the latest check; refresh them before declaring their current-head result.

### Source review and dataset admission

- The buildingSMART Duplex four-model audit completed on `a0c92b0...` in [run 52729153741](https://github.com/28royalpapi/Next3D/actions/runs/52729153741), artifact 18232386092. The audit pins the source repository commit and hashes all four original IFC2X3 files; attribution/license are CC BY 4.0. It finds shared Level 1 / Level 2 alignment across the architecture, combined MEP, electrical and rooms/heating models.
- Its report status is `SOURCE_BYTES_AND_IFC2X3_MODEL_AUDIT_COMPLETE_NOT_TRAINING_ADMITTED`. The combined MEP model contains many flow objects, but the audit reports zero `IfcSystem`, zero `IfcDistributionPort`, and zero `IfcRelConnectsPorts` / `IfcRelConnectsPortToElement` relationships across the examined files. Therefore this source set may support human review of discipline-separated projections, but it is not proof of a connected, coordinated MEP network and must not be admitted as a complete eight-sheet connected MEP training package.
- The VTT BIM4LCA source archive index completed on exact source checkpoint `a0c92b0...` in [run 52729153689](https://github.com/28royalpapi/Next3D/actions/runs/52729153689). Pinned IFC / WBDG / West Riverside audits were still active or queued at last inspection; do not promote their candidate views to reviewed training examples until their reports and human-review records are checked.

### Evidence boundaries and next actions

1. Refresh PR #25 head and all exact-head checks. Resolve any new real Windows/MCP failure; complete the desktop/shared gateway build, local MCP stdio smoke, AutoCAD 2027 compile and Revit version-matrix compile. A successful build is not installed-host acceptance.
2. Continue the four-host Windows application acceptance separately: actual app launch, live host discovery, native create/edit/select/undo, verified object read-back, save/close/reopen, and host-specific receipts for AutoCAD, Revit, FreeCAD and BIMCraft.
3. Publish the separate Phase 3 planning dataset to the authenticated Kaggle account, then pass the exact source binding, manifest, split, image-byte, review, rights and independent-validation gates. Do not submit or consume T4 until the preflight receipt authorizes it and a separate explicit submission action is approved.
4. Continue source work on complete same-building architecture/electrical/mechanical/ventilation/plumbing packages. Do not infer connected MEP topology from element counts, level alignment or a rendered floor view.
5. Preserve the separation between `planning_supervision` and `native_execution_evidence`; neither this handoff update nor a green CI run changes native-application acceptance status.

## Addendum — 30 December 2026, Windows matrix and planning-preflight checkpoint

This addendum supersedes the older Windows and Kaggle status snapshots above. Refresh the PR head and exact-head Actions checks before relying on these statuses.

### Source of truth

- PR #25 remains **open / draft**; do not merge or mark ready.
- Branch: `nextai-phase3-action-planning-20261228`
- Latest code head at this checkpoint: `41bab3d6abb00c76937c4e400e6ff3f780c03352`
- No local checkout/worktree was available to this remote repository session; the inspected state is the GitHub branch, PR and Actions state. Do not infer a local `git status`.

### Windows standalone / native connector CI

**The full Windows native connector job passed on exact head `41bab3d...`:**

- Run: https://github.com/28royalpapi/Next3D/actions/runs/52729905895
- Windows job: 163196541163 — **success**
- Typed host action handoff + FreeCAD adapter syntax job: 163196540552 — **success**
- Completed Windows steps:
  - standalone NextAI desktop and shared gateway build — success
  - local NextAI MCP server build — success
  - MCP stdio initialization and live tool-discovery smoke — success
  - AutoCAD 2027 native adapter compile — success
  - Revit 2021 / net48 — success
  - Revit 2022 / net48 — success
  - Revit 2023 / net48 — success
  - Revit 2024 / net48 — success
  - Revit 2025 / net8 — success
  - Revit 2025 / net10 — success
  - Revit 2026 / net8 — success
  - Revit 2026 / net10 — success
  - Revit 2027 / net10 — success

The Revit compatibility work in commits `8d7da239...`, `aa90930b...`, `e693af42...` and the later commits corrected the .NET Framework 4.8 API surface, moved multi-storey receipt state outside the transaction-group scope, switched footprint roof slope writes/read-back to the legacy-safe accessor methods, and made the shared ordinal string search compatible with net48. The stair edit scope now uses `RollBackOnFailureStairPreprocessor`: any failure message, including a warning, returns `ProceedWithRollBack`; the code does not delete or auto-dismiss the warning. The test asserts this fail-closed behaviour.

Recent supporting commits include:
- `8d7da2399da62e4ee1a3cf4993b490fc5c9277dc` — Revit .NET Framework 4.8 compatibility.
- `aa90930b4e04644d65dd5eca34fe002288dd7729` — multi-storey receipt scope and legacy roof API accessors.
- `e693af42d56a6dcec9453ebc61894828dcd9462e` — Revit 2021 shared API and receipt compatibility guards.
- `33e96d7d4ec6c920e3a5d5e06b51e11d34e43e7a` — net48-compatible ordinal matching.
- `41bab3d6abb00c76937c4e400e6ff3f780c03352` — roll back stair edit scopes on any failure message.

This is source compilation and MCP smoke evidence only. **It is not** installed Revit/AutoCAD GUI acceptance, and it does not prove native create/edit/undo/save/close/reopen acceptance in the actual applications.

### CI and test status on exact head

- Native connector workflow: Windows job and typed host/FreeCAD job succeeded in run 52729905895.
- Planning-supervision and trainer curriculum validation: [run 52729913069](https://github.com/28royalpapi/Next3D/actions/runs/52729913069) — success.
- Live UI capture contract: [run 52729912930](https://github.com/28royalpapi/Next3D/actions/runs/52729912930) — Windows and Ubuntu jobs both succeeded. This verifies the read-only UI capture contract only, not native application acceptance.
- buildingSMART Duplex four-model source audit: [run 52729912940](https://github.com/28royalpapi/Next3D/actions/runs/52729912940) — success.
- buildingSMART Duplex discipline-separated review views: [run 52729912992](https://github.com/28royalpapi/Next3D/actions/runs/52729912992) — success.
- BIMpedia Clinic source audit: [run 52729913006](https://github.com/28royalpapi/Next3D/actions/runs/52729913006) — success.
- VTT BIM4LCA archive index: [run 52729912957](https://github.com/28royalpapi/Next3D/actions/runs/52729912957) — success.
- Pinned IFC source audit [run 52729913018](https://github.com/28royalpapi/Next3D/actions/runs/52729913018), WBDG audit [run 52729913038](https://github.com/28royalpapi/Next3D/actions/runs/52729913038), and West Riverside review [run 52729913046](https://github.com/28royalpapi/Next3D/actions/runs/52729913046) were still running at the last observation. Re-query; do not treat their output as reviewed admission.

### Phase 3 planning dataset and Kaggle gate

- The 6,000-step Phase 3 target is explicitly **planning_supervision**. Native execution evidence is a separate training/acceptance class; the planning corpus must not fabricate native execution receipts.
- Kernel metadata and notebook attach both:
  1. `habeeblateef/nextai-phase2-final-adapter-verified-20261228` (verified Phase 2 lineage)
  2. `habeeblateef/nextai-phase3-planning-supervision-6000` (separate Phase 3 planning dataset)
- New helper: `training/nextai/operator_phase3/phase3_kaggle_preflight.py`; tests: `tests/nextai/test_phase3_kaggle_preflight.py`; workflow: `.github/workflows/nextai-phase3-kaggle-preflight.yml`.
- The helper distinguishes planning-supervision from native-execution evidence and checks the exact two source bindings, private/T4 metadata, planning manifest evidence class, full coverage, exact 2,400/298/298 splits, immutability, split hashes, one-manifest rule, manifest SHA sidecar and split-file SHA integrity. It runs the existing independent full manifest verifier after downloading the actual private Phase 3 dataset. Amatect rights and human-review checks are conditional on Amatect records actually being present in the corpus.
- Preflight run: [52729913013](https://github.com/28royalpapi/Next3D/actions/runs/52729913013), artifact [18232800358](https://github.com/28royalpapi/Next3D/actions/runs/52729913013/artifacts/18232800358). Workflow completed successfully, but the receipt is **BLOCKED**:
  - Kaggle authentication: success.
  - Phase 3 dataset private-list verification: false.
  - Phase 3 dataset downloaded: false.
  - No manifest was inspected.
  - Blockers: `PHASE3_DATASET_NOT_FOUND_IN_KAGGLE_MYPRIVATE_LIST` and `PHASE3_DATASET_NOT_VERIFIED_AS_PUBLISHED_AND_PRIVATE`.
  - `training_submission_allowed=false`; `training_kernel_push_attempted=false`; `gpu_training_started=false`.
  - Target remains 6,000 additional Phase 3 steps and 22,000 cumulative steps including the verified prior lineage.

**Do not push the kernel or consume T4 time.** The planning corpus still needs to be assembled/reviewed to the exact manifest contract, and the Phase 3 private Kaggle dataset must exist and be attached. A successful no-submit preflight workflow is not a PASS receipt and is not a training submission.

### Product acceptance and major remaining engineering work

- Installed-app acceptance remains outstanding for AutoCAD, Revit, FreeCAD and BIMCraft. Each needs actual app launch, live tool/schema discovery, native geometry creation/edit/selection, undo, native read-back, save/close/reopen and a versioned evidence receipt.
- The Revit code includes a native 3D StairEditScope path with straight/dog-leg runs, automatic landing, fail-closed rollback and post-commit ID/geometry read-back. It has compiled against the listed API packages, but no real Revit host execution/save-reopen acceptance is recorded.
- FreeCAD has multi-storey floor/slab/opening/stair/roof build paths and native Part geometry. Actual FreeCAD desktop acceptance remains unproven.
- MEP implementation is not yet a complete, coordinated building network across all hosts. Revit routed elements can connect internally through supported elbows, but the current contract explicitly does not claim equipment/building network integration, calculations, clash analysis or code compliance. AutoCAD's MEP path remains per-storey. Do not relabel schematic sheets or aligned IFC elements as a connected coordinated network.
- buildingSMART Duplex and BIMpedia Clinic source audits are useful partial sources; neither has established a complete, connected same-building eight-sheet architecture/electrical/HVAC/plumbing reference package. Preserve those admission limits.
- Do not claim any four-host acceptance, full Phase 3 corpus, immutable manifest, Kaggle publication or training completion without the separate evidence.

### Next actions

1. Continue from the latest PR head and refresh exact-head checks.
2. Complete remaining pinned IFC, WBDG and West Riverside source audits and independently review their discipline views. Keep their candidate/admission states explicit.
3. Publish/attach the separate private Phase 3 planning dataset, generate the exact immutable 2,400/298/298 manifest and SHA sidecars, and pass independent validation before any explicit submission step.
4. Begin separately receipted GUI acceptance in AutoCAD, Revit, FreeCAD and BIMCraft; do not substitute CI compilation or UI observation tests.
5. Continue real coordinated multi-storey MEP execution, especially across host-specific native objects, connector relationships, read-back and clash/clearance checks.



## Addendum — 30 December 2026, exact-head refresh `f37b4aaa5621`

### Current PR and working-state boundary

- PR #25 remains **open and draft**: https://github.com/28royalpapi/Next3D/pull/25
- Branch: `nextai-phase3-action-planning-20261228`; exact source head at this checkpoint: `f37b4aaa56216457b372725fb204d844daf24291`.
- No local clone/worktree is mounted in this execution environment. The inspected branch, files, commits and Actions results are the remote GitHub state; no local `git status` is claimed.
- This addendum is documentation-only. It does not represent an application acceptance receipt, dataset approval, or training submission.

### Windows standalone and native connector — exact-head pass

- Exact-head native connector run: [52730459784](https://github.com/28royalpapi/Next3D/actions/runs/52730459784) — **success**.
- Windows job 163198398304 passed:
  - standalone NextAI desktop/shared gateway build;
  - local NextAI MCP server build;
  - MCP stdio initialization and live tool-discovery smoke;
  - AutoCAD 2027 adapter compilation;
  - Revit 2021–2027 pinned API matrix compilation (including net48 and net8/net10 target combinations).
- Typed host action handoff + FreeCAD adapter syntax job 163198398681 — **success**.
- The Revit 2021 compatibility regression was fixed without masking compiler errors. Multi-storey receipt state is scoped outside the transaction-group try block; footprint-roof slope values use Revit's direct get/set accessors; legacy .NET-compatible finite-number and ordinal search operations are used; the MEP type inspector returns its serialized JSON string.
- The stair edit-scope commit now uses `RollBackOnFailureStairPreprocessor`: it enumerates Revit failure messages and returns `ProceedWithRollBack` when any message exists. It returns `Continue` only for an empty failure list. The implementation does not delete, downgrade or dismiss host messages. Regression tests assert the rollback condition.
- AutoCAD's MEP smoke fixture explicitly requests the MEP disciplines. The test continues to require the exact create-tool ID and asserts that the inspection tool is read-only, unavailable as a builder, and cannot produce executable units. No production execution or approval guard was loosened.
- Exact-head live UI capture contract: [52730459755](https://github.com/28royalpapi/Next3D/actions/runs/52730459755) — Windows and Ubuntu jobs passed. This confirms the read-only UI capture/schema contract, not actual installed-host acceptance.

**Evidence boundary:** CI has compiled the Windows workspace, MCP server, AutoCAD and Revit adapters. No receipt has yet demonstrated launching the installed applications, live native create/edit/select/undo, verified object read-back, save/close/reopen, or acceptance in AutoCAD, Revit, FreeCAD and BIMCraft.

### Phase 3 planning and Kaggle — validator green, dataset publication blocked

- Exact-head planning-supervision/trainer validation: [52730459862](https://github.com/28royalpapi/Next3D/actions/runs/52730459862) — success. It compiled the trainer and planning utilities, recomputed byte-level hashes for approved reference PNGs, and passed planning dataset, conversion and trainer integration tests.
- Exact-head Kaggle preflight: [52730459859](https://github.com/28royalpapi/Next3D/actions/runs/52730459859), artifact 18232755841 — workflow success, but the actual receipt is **`BLOCKED`**:
  - Kaggle authentication: success.
  - `habeeblateef/nextai-phase3-planning-supervision-6000` found in private dataset listing: false.
  - Dataset download: false; manifest inspection: none.
  - `training_submission_allowed=false`.
  - `training_kernel_push_attempted=false`; `gpu_training_started=false`.
  - Blockers: `PHASE3_DATASET_NOT_FOUND_IN_KAGGLE_MYPRIVATE_LIST` and `PHASE3_DATASET_NOT_VERIFIED_AS_PUBLISHED_AND_PRIVATE`.
  - Required training target remains 6,000 Phase 3 planning-supervision steps and 22,000 cumulative optimizer steps including prior verified lineage; expected splits remain 2,400 / 298 / 298.
- The workflow is deliberately a no-submission preflight. Its success means the gate ran and emitted a blocked receipt; it does not mean the dataset is published, the kernel was pushed, or T4 training began.
- Do not submit the kernel or consume GPU time until the Phase 3 dataset is published/attached and the exact source, immutable manifest, split sidecars, byte hashes, review, rights and independent verification gates produce an authorizing receipt.

### Exact-head source audit and view-review status

- buildingSMART Duplex four-model audit: [52730459880](https://github.com/28royalpapi/Next3D/actions/runs/52730459880) — success.
- buildingSMART Duplex discipline-view render: [52730459864](https://github.com/28royalpapi/Next3D/actions/runs/52730459864) — success; 12 model-derived discipline views were produced. The audited IFC set has zero IFC systems, distribution ports or port-connection relationships. The rendered ventilation evidence is especially weak (Level 1 has no selected geometry and Level 2 only an isolated element). Keep all views as review candidates, not positive MEP examples.
- West Riverside four-discipline review: [52730459958](https://github.com/28royalpapi/Next3D/actions/runs/52730459958) — success. Four pinned IFC4 sources were byte-hash verified, and eight Level 1/Level 2 architecture, mechanical/HVAC, plumbing and electrical candidate sheets were rendered. The mechanical, plumbing and electrical files contain genuine IFC system and port/connection relationships (466 / 65 / 221 systems respectively; 19,766 / 8,907 / 1,749 port-to-port relationships; 39,532 / 17,814 / 3,498 port-to-element relationships). This is the strongest current MEP source candidate, not an approved training reference.
  - The source audit status is `NOT_ADMITTED_REFERENCE_MODEL_ONLY`.
  - All eight rendered views remain `PENDING_HUMAN_VISUAL_REVIEW`, `training_eligible=false`; the report's `positive_training_eligible` is false.
  - Visual inspection found readable architecture plans, dense mechanical/HVAC projections and broadly distributed electrical symbols. The plumbing projections are visibly sparse relative to the source relationship counts: Level 1 shows only a small number of short runs and Level 2 a few disconnected-looking groups. Treat this as an extraction/visual-review discrepancy to resolve; relationship counts alone do not establish a complete, correctly projected, flowing network.
  - Source attribution/license is CC BY 3.0 Unported; attribution to Solihin, W. / OpenIFC Model Repository / University of Auckland is required.
- WBDG two-storey office audit/views: [52730459737](https://github.com/28royalpapi/Next3D/actions/runs/52730459737) — success. Audit explicitly classifies it as `ARCHITECTURE_ONLY_CANDIDATE_PENDING_USER_VISUAL_AND_HOST_PLAN_REVIEW_MEP_NOT_ADMITTED`; MEP source has no IFC system/port connection relationships, combined MEP views are not discipline-separated, and structural storey views were nonrenderable. Respect WBDG source-citation terms.
- BIMpedia Clinic source audit: [52730459854](https://github.com/28royalpapi/Next3D/actions/runs/52730459854) — success.
- VTT BIM4LCA official archive index: [52730459741](https://github.com/28royalpapi/Next3D/actions/runs/52730459741) — success; an archive index is not yet a visually reviewed drawing set.
- The larger pinned IFC source audit [52730459863](https://github.com/28royalpapi/Next3D/actions/runs/52730459863) was still in progress at this checkpoint. Re-query before using its output.
- Source audit success, rendered PNG/SVG files, IFC system counts or shared floor labels do not confer human approval or training admission. All positive examples still require independent visual review, same-building/level identity validation, source-rights review, exact immutable manifests and held-out split controls.

### Next execution priorities

1. Keep the Windows build/compile lane green and begin independently receipted GUI acceptance in the actual four host applications. A compiled adapter is not installed-host acceptance.
2. Publish and attach the private Phase 3 planning dataset to Kaggle. Then run the full manifest/split/sidecar/hash/rights/review validation and require a separate authorizing receipt before any kernel submission.
3. Investigate why West Riverside's plumbing IFC relationship counts do not translate into convincing projected plan geometry; improve the view extraction only with a testable geometry/level-selection correction, not by lowering review thresholds.
4. Continue the pinned IFC audit and inspect BIMpedia/VTT/WBDG source reports; admit no candidate without the required human review and provenance evidence.
5. Continue real coordinated multi-storey MEP execution, including host-specific native objects, connector/read-back verification and cross-discipline coordination. Do not describe schematics or IFC relationship counts alone as engineering acceptance.

## Addendum — 30 December 2026, West Riverside system-specific MEP view extraction

This update supersedes the prior broad-view-only West Riverside observations above. It records an additional model-derived diagnostic extraction; it does not change the source's training-admission status.

### PR/code state

- PR #25 remains **open, draft, not merged**.
- Branch: `nextai-phase3-action-planning-20261228`.
- System-view implementation and strict workflow guard are on code head `dfb26b1eb3e4f642959c61f1cfcea4b4fc0b768f`.
- The technical review document was updated in commit `05665b9f022fbf583e043e8e1f3245b215076100`, which is the latest PR head at this checkpoint.
- No local clone/worktree was available for local git status; all inspections and writes were against the GitHub branch.

### New implementation and CI evidence
The extractor now supports exact IFC STEP-ID selections under the West Riverside entry in `reference_source_registry.v1.json`. It resolves `IfcRelAssignsToGroup` members, restricts them to MEP products contained on the selected storey, and emits separate system-only and architecture-context PNG/SVG diagnostics. The report includes member class counts, port counts, `IfcRelConnectsPorts` and `IfcRelConnectsPortToElement` relationship counts, and union-find component statistics.

Pinned selectors:
- Mechanical IFC: 2042895 (SA / Supply Air), 2073318 (RA 52 / Return Air).
- Plumbing IFC: 681143 (Domestic Cold Water 3), 689533 (Sanitary 26).
- Electrical IFC: 130026 (System 32; light-fixture membership only).

Tests were added for exact STEP ID selection, unknown-system fail-closed behavior, filtering by system membership plus storey containment, graph diagnostics and deterministic output naming.

Strict workflow: https://github.com/28royalpapi/Next3D/actions/runs/52731632998
- Job `163202363455`: **success**.
- IFC extractor tests: success.
- Four pinned IFC4 source files and byte hashes: success.
- Broad Level 1/Level 2 extraction: success.
- All eight broad discipline views and source hashes: success.
- All pinned system IDs present; system view reports remain review-only and training-ineligible: success.
- PNG/SVG/report upload: success.
- Artifact: [18233108236](https://github.com/28royalpapi/Next3D/actions/runs/52731632998/artifacts/18233108236), `nextai-phase3-west-riverside-four-discipline-review`, 12,287,569 bytes.

### Actual extracted results and visual disposition

The report records 8 broad views, 10 selected system/storey records and 8 renderable system views. Its overall status remains `MODEL_DERIVED_VIEWS_GENERATED_REVIEW_REQUIRED`; `positive_training_eligible=false`.

- Supply air / SA 2042895:
  - Level 1: 203 storey-contained MEP products, 1,571 projected segments. The system-only image shows recognizable distributed duct runs and fittings.
  - Level 2: 223 products, 1,669 segments, but the visible geometry is fragmented into many short markers/isolated pieces; not a complete floor plan.
- Return air / RA 52 2073318:
  - Level 1: 87 products, 308 segments; several localized duct routes with bends are visible.
  - Level 2: 60 products, 258 segments; the view is sparse and fragmented.
- Domestic cold water 3 / 681143:
  - Level 1: only 1 MEP product on the selected level and 10 segments; visually one small isolated loop-like geometry, not a whole-floor route.
  - Level 2: 36 products and 370 segments; a longer trunk-like run with branches is visible, but this remains partial and lacks room/fixture semantics, flow validation and a whole-building route.
- Sanitary 26 / 689533:
  - Level 1: only 1 MEP product and 15 segments; visually a small isolated loop, not a whole-floor drainage network.
  - Level 2: 111 products and 890 segments; a horizontal route with multiple vertical branches is visible, but it remains a model-derived partial projection without fixture/room identity, drainage slope/invert levels or verified whole-floor connectivity.
- Electrical system 32 / 130026:
  - 71 group members in the source IFC, but **zero MEP members contained on either selected storey**, zero ports and zero port relationships for the selected system. Both storey records correctly report `NO_SYSTEM_MEMBERS_ON_STOREY`; no circuit visual was generated. This STEP group is identified as light-fixture membership only, not a cable/conduit/circuit route.

### Interpretation limits

The relationship counts are exact IFC source relationships within each selected group. The connected-component calculation is only a graph diagnostic over IFC group members and explicit port relationships. It is **not** proof of continuous flow, complete network routing, correct equipment assignment, hydraulic/airflow sizing, pressure loss, balancing, electrical circuit continuity, clash clearance or code compliance.

The extra system-specific images materially improve traceability and isolate the weak broad MEP views, but they do not solve source completeness:
- Upper-level HVAC remains fragmented.
- Lower-level domestic water and sanitary views are single-object fragments.
- Upper-level water and sanitary are partial route projections, not full plans.
- The electrical system chosen has no selected storey members.
- The source remains a model-derived review candidate and not eight source-authored, dimensioned discipline sheets.

All 10 system records retain `training_eligible=false` and `review_status=PENDING_HUMAN_VISUAL_REVIEW`. No human engineering approval, native host reconstruction, or positive training admission is implied. The expanded review and exact findings were appended to `training/nextai/operator_phase3/reference_images/WEST_RIVERSIDE_MODEL_DERIVED_VIEW_TECHNICAL_REVIEW_2026-12-29.md`.

### Latest core CI and Kaggle status

On code head `dfb26b1...`:
- Windows native connector run [52731632985](https://github.com/28royalpapi/Next3D/actions/runs/52731632985): **success** — desktop build, MCP build/smoke, AutoCAD 2027 compile and all nine Revit year/runtime targets passed.
- Typed host handoff + FreeCAD/Python contract job: **success**.
- Planning-supervision validation [52731633046](https://github.com/28royalpapi/Next3D/actions/runs/52731633046): **success**.
- Live UI capture contract, Windows and Ubuntu [52731633010](https://github.com/28royalpapi/Next3D/actions/runs/52731633010): **success**.
- BIMpedia Clinic audit [52731632897], VTT index [52731633047], WBDG audit/views [52731633106], buildingSMART Duplex audit [52731633008] and Duplex discipline views [52731632895]: **success**.
- Pinned IFC source audit [52731633077] was still in progress at last check; re-query.

Phase 3 Kaggle preflight [52731632943] ran successfully as a workflow but its receipt is still **BLOCKED**: Kaggle authentication passed; the Phase 3 dataset is not present in the private Kaggle dataset list, no dataset download/manifest inspection occurred, and no kernel push or GPU training started. Required splits remain 2,400 / 298 / 298; Phase 3 target remains 6,000 planning steps, cumulative target 22,000. Do not submit until actual publication/private listing, dataset download, immutable manifest + sidecar/split hashes and independent verifier all pass.

### Next actions

1. Re-query checks on documentation head `05665b9...` (the code head remains `dfb26b1...`); resolve only real new failures.
2. Continue the remaining pinned IFC source audit and inspect its provenance/rights/review report.
3. Continue West Riverside geometry-quality work: explain why Level 1 plumbing group membership reduces to one contained product per system while the full systems are much larger; improve source/storey assignment only from verified IFC relationships and spatial containment, not by relaxing filters.
4. Human-review the new focused images and source rights before deciding whether any narrow task is suitable for planning-supervision. Do not treat them as a complete eight-sheet MEP package.
5. Keep native AutoCAD/Revit/FreeCAD/BIMCraft GUI acceptance separate and unclaimed until actual host-run create/edit/select/undo/save/close/reopen receipts exist.
6. Publish the private Phase 3 planning dataset and produce/verify the immutable 2,400/298/298 corpus before any explicit Kaggle submission or T4 use.


## Addendum — 30 December 2026, native Revit stair/MEP route implementation and exact-head CI

### Current PR and source-of-truth boundary

- PR #25 remains **open, draft, not merged**: https://github.com/28royalpapi/Next3D/pull/25
- Branch: `nextai-phase3-action-planning-20261228`.
- Latest checkpoint head: `e9cac48ead5d858ba12f803e91c7de9548f30d61` (a documentation/status-only commit on top of implementation code head `da7f096ae4222a88427be591ab94a493353eaa7b`).
- No local clone/worktree is mounted in this execution environment. All branch, file and CI inspections/commits below are remote GitHub state; no local `git status` is claimed.
- This handoff is a checkpoint, not a claim of installed-host acceptance or a Kaggle training run.

### Commits applied in this continuation

- `8174a269b1314fddfde16a0e54fd134b48294907` — bounded retries for transient BIMpedia source-download network failures. Permanent HTTP errors and invalid/oversized/HTML content still fail immediately; three regression tests cover recovery, 404 and invalid payloads.
- `b62af5d60cafe559c8f963775fcd50f5dfefb7d2` — connects the approved Revit multi-storey 3D floor-plan flow to its existing native Stairs builder; adds exact riser/landing/footprint requirements and 0/90-degree stairwell orientation.
- `32662a3bcafb921ed86deaf734e142cf9c5198e0` — preserves existing massing/shell semantics while allowing native-parametric stair intent; fixes orientation test assertions.
- `110227549752217e27b6bf85166edc1398f2ead3` — corrects native-parametric build receipts so they do not claim floor slabs, slab openings or a roof shell that were not generated in that mode.
- `07c60d38ebb8115b70c68594f08d05f3b0f5c6de` — adds read-only exact MEP connector inventory plus optional paired start/end connector binding for Revit Pipe/Duct/Conduit/CableTray routes, with connector validation, reciprocal read-back and failure cleanup.
- `19aca0e07b83f6f68d50e9c8a0c6ca993fc37ee2` — corrects connector coordinate conversion to millimetres and revalidates that failed route cleanup leaves original host connectors unconnected.
- `da7f096ae4222a88427be591ab94a493353eaa7b` — aligns MEP connector regression assertions with implementation and checks the cleanup guard.

### Latest exact-head CI — PASS

- Latest Windows/native code CI: https://github.com/28royalpapi/Next3D/actions/runs/52742720411 — **success** on implementation code head `da7f096ae4222a88427be591ab94a493353eaa7b`, the direct parent of this documentation/status-only checkpoint. The checkpoint does not modify Windows/native source files.
- Windows job `163239758522` — **success**: standalone NextAI desktop/shared gateway build; local MCP server build; MCP stdio/tool-discovery smoke test; AutoCAD 2027 pinned adapter compilation; Revit 2021–2027 pinned API compilation.
- Typed host action handoff / FreeCAD Python connector job `163239758209` — **success**: native action handoff and existing host contract tests; Phase 2 model recovery and multimodal export gates; Python connector module compilation.
- These CI checks prove build/test compatibility only; they do not prove an interactive Revit/AutoCAD session, real native geometry creation, full MEP acceptance or save/close/reopen persistence.

### Native Revit stair implementation

- The multi-storey Revit action now calls the existing strict native `CreateStair` implementation for explicit 3D stair intent. It creates a real Revit `Stairs` parent and one or two `StairsRun` elements; dog-leg/half-turn uses Revit's automatic `StairsLanding`.
- The stair contract requires exact levels, stairwell rectangle, clear width, tread depth and explicit integer riser count. Dog-leg/half-turn also requires an explicit landing gap and an even riser count. Unsupported shapes, missing values, insufficient footprints or Revit landing/read-back failures stop the build.
- It verifies committed parent/run/landing IDs and UniqueIds, actual risers/treads, widths and landing parent/automatic status. Revit failure messages fail the edit scope closed.
- `native_parametric_model` explicitly does not generate floor slabs, slab openings or a roof shell; `three_dimensional_massing` retains its existing shell behaviour.
- The 2D detail-only path remains separate. No live Revit run, geometry screenshot, undo/save/close/reopen result or desktop acceptance receipt has been captured.

### Native Revit MEP endpoint implementation

- `revit.inspect_mep_types` now adds a read-only live-project physical End-connector inventory (up to 2,000, with truncation flagged), including exact owner ElementId/UniqueId, connector ID, domain, origin and basis-Z direction.
- `revit.create_mep_route` accepts optional `start_connection` and `end_connection`, but only as a pair. It requires exact current project owner ID and UniqueId, connector ID, expected origin and direction. It rejects stale owners/connectors, wrong domains, non-physical/non-end connectors, already-connected endpoints, changed geometry/orientation and route-direction mismatch.
- Native route endpoints are connected with Revit's connector API. Both connections must be reciprocal in post-commit read-back. If verification fails, the action deletes the generated route/fittings and verifies both original connectors are open again.
- The receipt only claims the submitted route and its exact two endpoint attachments. `full_building_network_graph_verified=false` remains explicit. No branch/tee/transition/valve/whole-building orchestration, sizing, flow/pressure/load calculations, clash checks or code compliance are claimed.
- This code compiled in CI; it is not a live-project route acceptance. No save/close/reopen receipt exists.

### Phase 3 reference and Kaggle state

- Four approved PNG previews are in the reference folder. A-201/A-202/E-101 are the identified same-building 17 x 9 m house sheets; the generic plumbing detail is unrelated and excluded from that house.
- M-101 is an indexed same-building HVAC source candidate, but its floor level and original DXF/PDF/SVG bytes are not verified/materialized. Five requirements remain unverified for the eight-sheet same-building MEP group: upper electrical, ground/upper HVAC and ground/upper plumbing.
- The Innerscene source index declares 14 sheets; 12 individual sheet pages have been identified, but two remain unidentified. The corrected source audit rejected 11 anti-bulk guard responses and one M-101 request was rate-limited (HTTP 429); zero original source files were accepted.
- Earlier Kaggle preflight: https://github.com/28royalpapi/Next3D/actions/runs/52742648498; artifact `18236643771` (PR merge-ref checkout).
- Latest exact-checkpoint Kaggle preflight: https://github.com/28royalpapi/Next3D/actions/runs/52743457733; artifact `18238130914`, receipt commit `e9cac48ead5d858ba12f803e91c7de9548f30d61`. Authentication succeeded, but the actual receipt remains **`BLOCKED`**: `phase3_dataset_private_list_verified=false`, `phase3_dataset_downloaded=false`, `dataset_manifests_inspected=[]`, `training_submission_allowed=false`, `training_kernel_push_attempted=false` and `gpu_training_started=false`.
- Latest exact-checkpoint planning-supervision validation: https://github.com/28royalpapi/Next3D/actions/runs/52743457746 — **success**. It compiled trainer/planning utilities, recomputed approved image SHA-256 values, and passed planning dataset/conversion/trainer integration tests. This does not publish the missing Kaggle dataset or authorise training.
- The preflight receipt records merge ref `8cc3266b835653d8a6ac9feed5654aab1724785d`; GitHub confirms its second parent is PR head `19aca0e07b83f6f68d50e9c8a0c6ca993fc37ee2`. This is the expected pull-request merge checkout, not a source mismatch.
- Required target remains 6,000 additional Phase 3 planning-supervision optimizer steps, 22,000 cumulative with verified prior lineage, and 2,400/298/298 train/validation/test records. The Phase 3 dataset is not visible in Kaggle's `myPrivate` listing. No manifest was inspected and no training was submitted or started.

### Remaining work — do not close these as complete

1. Run the multi-storey stair implementation in an installed Revit project with a reviewed explicit staircase; verify native geometry, levels, landing, failure rollback and save/close/reopen persistence.
2. Test the MEP connector inventory and route against real equipment/stubs in a live Revit project, then verify undo, failure cleanup and saved/reopened network state.
3. Complete separate live desktop acceptance in AutoCAD, Revit, FreeCAD and BIMCraft; CI compile/smoke checks are not substitutes.
4. Obtain authorized original source files or a source-owner-provided bundle for the Innerscene set; verify all 14 index sheets, exact building/level relationships, file bytes and hashes. Do not reuse unrelated generic plumbing.
5. Prepare the full reviewed host-specific `planning_supervision` records, immutable manifest and sidecars; publish the private Phase 3 dataset, rerun preflight and only then consider a separately explicit kernel submission.
6. Continue MEP branch/tee/transition work and cross-host orchestration only after live connector/type, same-building and engineering-review evidence exists.



## Addendum — 30 December 2026, FreeCAD MEP validation and executable stair-continuity contract

This addendum supersedes earlier checkpoint heads and status observations above. Re-fetch PR #25 and exact-head Actions before resuming.

### Current branch and evidence boundary

- PR #25 remains open and draft; not merged or marked ready.
- Branch: `nextai-phase3-action-planning-20261228`.
- Current implementation head before this handoff update: `8555b0edd3cfd865969d0e201ed50867f5e93be0`.
- No local Git clone/worktree is mounted in this execution environment. The branch and source files were inspected and changed through GitHub; no local `git status` or local build is claimed.

### Changes in this continuation

- `f367f574f05de8864ee24ecb99c3bd9b2a97c02a` — hardened FreeCAD schematic MEP validation: every device/route must use a discipline explicitly declared by the sheet; route points must be finite and within the architectural envelope; consecutive duplicate points are rejected; malformed service/element/route collections fail before host writes. The MEP sheet title now records the complete declared discipline list instead of accidentally inheriting the last loop variable.
- `12cadb0c283bd39102bcc82a20d2d81e234754af` — fixed the regression test's import path for the FreeCAD builder module.
- `36b82367708db6b1e92aba78e67d010ead360a9f` — added the FreeCAD multi-storey MEP regression test to native CI path filters and test commands, and added the MEP builder to Python compilation. This corrects a real coverage gap: the earlier green native workflow did not execute that test file.
- `8555b0edd3cfd865969d0e201ed50867f5e93be0` — extracted stair flight/landing bounding-box continuity into the pure `verify_stair_landing_bounds` contract. The FreeCAD builder now checks both landing interfaces, full clear-width overlap, intermediate elevation and upper-floor elevation through that shared function. Added positive and negative geometric tests for disconnected/misaligned flights and insufficient overlap.

### CI observations

- On preceding PR head `12cadb0c283bd39102bcc82a20d2d81e234754af`, the native connector workflow run [52747946572](https://github.com/28royalpapi/Next3D/actions/runs/52747946572) had its Python contract job complete **success**; the Windows job was cancelled by subsequent branch activity. That Python run preceded the CI wiring commit, so it is not evidence that the new MEP regression file was executed.
- The MEP test is now explicitly present in both push and pull-request path filters, and its unittest command is present once in the Python job. The MEP builder is also included in `py_compile`.
- The new pure stair-boundary tests and FreeCAD builder integration are committed on `8555b0e`; exact-head CI for this revision must be checked before reporting them as passed.
- The previous exact-head Windows run [52745608253](https://github.com/28royalpapi/Next3D/actions/runs/52745608253) passed both jobs on `ffa7715`: standalone desktop/shared gateway, MCP server and stdio discovery, AutoCAD 2027, Revit 2021–2027, typed host handoff, FreeCAD syntax and the previously configured stair geometry suite. It does not prove live host acceptance.

### Kaggle state

- The exact preflight artifact from run [52745615938](https://github.com/28royalpapi/Next3D/actions/runs/52745615938), artifact `18237768215`, was downloaded and inspected.
- Receipt status: **BLOCKED**; `training_submission_allowed=false`; Kaggle authentication succeeded, but the Phase 3 dataset was not present in the private list, no dataset was downloaded, no manifest was inspected, no kernel push was attempted and GPU training did not start.
- Required splits remain 2,400 / 298 / 298, with 6,000 additional Phase 3 planning-supervision steps and 22,000 cumulative optimizer steps. No training submission is authorised.

### Remaining priorities

1. Inspect exact-head native CI on `8555b0e` and confirm the MEP and stair tests actually ran; fix any real failures.
2. Keep the Windows standalone build and MCP/AutoCAD/Revit matrix green on the latest head.
3. Run installed-host acceptance separately for AutoCAD, Revit, FreeCAD and BIMCraft: native create/edit/select/undo/save/close/reopen, object identity, geometry read-back and versioned receipts. No such four-host acceptance is complete.
4. Continue from schematic MEP toward genuinely connected native systems, including cross-storey networks, branches/fittings, endpoint binding, read-back, clash/clearance and engineering review. Do not call the present FreeCAD/AutoCAD schematic writers connected MEP.
5. Continue actual 3D stair host acceptance and broaden geometry cases only with verified native read-back. The new pure bounds contract is not a GUI acceptance receipt.
6. Complete source rights/provenance and human review for the missing same-building MEP sheets and the full 2,400/298/298 reviewed planning corpus; publish the immutable manifest and sidecar; rerun Kaggle preflight. No Phase 3 training has started.

## Addendum — 30 December 2026, FreeCAD MEP and stair regression recovery

PR #25 remains open and draft; do not merge or mark ready. Re-query GitHub before resuming.

### Current state
- Branch: nextai-phase3-action-planning-20261228.
- Implementation head before this handoff-only update: 232ff9a9490d628190ecad816cd6a086917d2d01.
- No local Git clone/worktree is mounted in this environment. All source and branch operations were performed through GitHub; no local git status is claimed.

### Implemented in this continuation
- f367f574f05de8864ee24ecb99c3bd9b2a97c02a: FreeCAD schematic MEP validation now rejects undeclared disciplines, malformed collections/points, non-finite route/device coordinates and zero-length consecutive route segments. The sheet title records the complete discipline scope.
- 12cadb0c283bd39102bcc82a20d2d81e234754af and 9d2ddae13b0ad4032f24ed659bb4960db0e4f015: corrected regression-test import roots and title-scope assertions after CI exposed both defects.
- 36b82367708db6b1e92aba78e67d010ead360a9f: wired test_freecad_multistorey_mep_native_tool.py into native CI path filters and its Python test command; included the MEP builder in Python compilation. Previously the test existed but was not executed by native CI.
- 8555b0edd3cfd865969d0e201ed50867f5e93be0: extracted FreeCAD dog-leg/half-turn bounding-box continuity into the pure verify_stair_landing_bounds contract and added positive/negative geometry cases.
- 5c94716742bf56e57d6a20cd3216ccf64c39774c: removed an accidental duplicate freecad.create_mep_route_3d live-tool registration and added a runtime uniqueness regression over the actual FreeCAD tool catalogue.
- 232ff9a9490d628190ecad816cd6a086917d2d01: strengthened stair continuity to verify actual landing depth and inter-flight gap against the approved specification, in addition to both physical flight interfaces, full clear-width overlap and elevation datums.

### CI on exact implementation head 232ff9a
- Native connector PR run https://github.com/28royalpapi/Next3D/actions/runs/52748855288: PASS, both jobs.
  - Python job 163260459758: PASS. It executed the new stair bounds test, FreeCAD MEP validation test and live-tool uniqueness test; the typed host action/FreeCAD contract suite and connector Python compilation completed.
  - Windows job 163260460249: PASS. Standalone NextAI desktop/shared gateway, MCP server, stdio initialization/tool discovery, AutoCAD 2027 compilation and Revit 2021–2027 API/runtime matrix completed.- Planning-supervision run https://github.com/28royalpapi/Next3D/actions/runs/52748855411: PASS.
- Live UI capture contract https://github.com/28royalpapi/Next3D/actions/runs/52748855349: PASS.
- BIMpedia source audit https://github.com/28royalpapi/Next3D/actions/runs/52748855380: PASS.
- buildingSMART Duplex four-model source audit https://github.com/28royalpapi/Next3D/actions/runs/52748855447: PASS.
- VTT BIM4LCA archive index https://github.com/28royalpapi/Next3D/actions/runs/52748855502: PASS.
- WBDG and West Riverside view extraction were still in progress at this checkpoint; inspect final results and human-review dispositions before admitting anything to training.

### Important CI failure and resolution
The first execution after adding the previously omitted FreeCAD MEP test failed for two test-harness reasons: the dynamic module import omitted the adapters/universal-host dependency root, and a source assertion expected the old single-line title-property expression. Both were corrected. The rerun on the exact PR head above passed. Production approval, transaction rollback, geometry validation and dataset gates were not relaxed.

### Kaggle preflight — exact PR head, still BLOCKED
- Preflight run https://github.com/28royalpapi/Next3D/actions/runs/52748855282, artifact 18240935111, was downloaded and its JSON receipt inspected.
- Artifact merge commit b546b28800ed69d23e79f936107bb8784d965cc2 has the exact PR head 232ff9a9490d628190ecad816cd6a086917d2d01 as its second parent.
- Receipt status BLOCKED; training_submission_allowed=false. Kaggle authentication succeeded, but the Phase 3 private dataset was not found; no Phase 3 dataset download or manifest inspection occurred; no kernel push was attempted and GPU training did not start.
- Required splits remain 2,400 / 298 / 298. Phase 3 remains 6,000 additional planning-supervision steps and 22,000 cumulative optimizer steps. No training submission is authorised.

### Still outstanding
1. Installed-app create/edit/select/undo/save/close/reopen acceptance in all four native hosts. Green CI and pure geometry contracts are not installed-host acceptance.
2. FreeCAD and Revit actual native 3D stair execution and reopened geometry evidence; AutoCAD stair tooling is also code-level until its desktop receipt exists.
3. Coordinated connected MEP: current FreeCAD 3D pipe/duct routes are separate straight segment solids in a compound; elbows, reducers, tees, valves, hangers, equipment connections, network graph, sizing, clash and code checks are not implemented/verified. Current schematic overlays remain schematic.
4. Human-reviewed, rights-cleared same-building MEP reference sheets and host-specific ordered action plans; source candidates/model-derived views are not automatically approved source drawings.
5. Full reviewed Phase 3 corpus (2,400/298/298), immutable manifest and SHA-256 sidecar, private Kaggle publication/attachment and a new preflight receipt with PASS and training_submission_allowed=true.
6. Continue the Windows standalone product beyond compilation: installed-host discovery, real view embedding/selection, persistence, packaging and release acceptance.

No native application acceptance, Phase 3 dataset completion, Kaggle submission or GPU training is claimed by this addendum.

## Addendum — 30 December 2026, typed FreeCAD stair action and installed-host acceptance harness

PR #25 remains OPEN and DRAFT. Do not merge or mark ready. Current implementation head for the evidence below: 5755ecb209d56761c81befffc85e52173439cdb8.

### Implemented since the 232ff9a checkpoint

- 4660b55d6cc53f2f6c80bc7dc0fe46af9fc03244: added an isolated installed-FreeCAD dog-leg stair acceptance macro and receipt validator.
- 5156c31c3697f7bfd3b1a7e31209201ffc9751b8: wired the acceptance macro into CI syntax and static contract checks.
- 2bf3ef6a5a9325d4a3cb4b3c8e00fa9d6e9342d4: introduced a typed write tool, freecad.create_stair, with source/upper level IDs and approved stair-spec JSON. Multi-storey building creation now persists stable level order and floor-plate datums on its native BuildingPart anchors.
- da15780b808a1cb802b28db3e54ee19c09e9795c: corrected level ordering to use the canonical level-stack sequence.
- 8e466d07945d108b1134f58edd90e9ea94bcbb85: added runtime/schema/undo tests for the typed FreeCAD stair action and wired them into native CI.
- f1d45e5aad6f5bab8f57dd0fd473aef463c38f6e: changed the FreeCAD stair acceptance macro to exercise the typed approved action handoff rather than calling the private builder directly.
- 17dedda0b84306ac952fa121e9c17de06093fcf6: strengthened the acceptance receipt to identify the typed request, operation and schema hash.
- 76ad94619bbced38f8980cdb2b3d38b43b9e7b74: added exact native slab-bound and approved opening-schedule checks before stair creation.
- 9b49013950d0725d300c1969f2102ceb58885df1 and 04345539e5108e6d746b3a3ebda9babf14e5576f: added stable floor_slab semantic identity to native slabs and required it for stair execution.
- 49119ee1edf8a6ab6785861fade80581bac480ea: added through-void sampling across the upper slab thickness and exact expected stair-object count verification.
- 5755ecb209d56761c81befffc85e52173439cdb8: corrected a regression assertion to match the production semantic slab-kind check.

The typed FreeCAD stair action now requires exactly one native level anchor and one native floor slab for each adjacent level; verifies anchor order, elevations, floor-plate bounds, semantic slab identity, slab opening metadata/count and actual through-void geometry; then creates and reads back native stair solids in a transaction. Dog-leg/half-turn output requires two flights plus one landing and verified continuity. The action remains undoable and reports save/reopen as not performed until the acceptance macro executes those steps.

### Exact-head CI — 5755ecb

- Native connector PR run https://github.com/28royalpapi/Next3D/actions/runs/52751011027: **PASS**, both jobs.
  - Typed host action/FreeCAD Python contract job 163267737662: **PASS**. New FreeCAD stair tool schema/undo tests, slab/opening validation tests, stair geometry tests and acceptance receipt/macro checks executed successfully. Python compilation covered the stair acceptance macro, receipt validator, native action dispatcher, FreeCAD floorplan builder and MEP builder.
  - Windows desktop/MCP/AutoCAD/Revit job 163267737945: **PASS**. Standalone desktop/shared gateway, MCP server, stdio initialization/tool discovery, AutoCAD 2027 and Revit 2021–2027 builds completed.
- Live UI capture contract run 52751011090: **PASS**.
- BIMpedia Clinic source audit run 52751011031: **PASS**.
- VTT BIM4LCA archive index run 52751010987: **PASS**.
- West Riverside, WBDG and pinned IFC extraction/audit workflows were still in progress at this checkpoint; inspect final outputs and human-review dispositions before admitting source material to training.

### Kaggle — exact PR head, still BLOCKED

- Preflight run https://github.com/28royalpapi/Next3D/actions/runs/52751011026, artifact 18240872177, was downloaded and inspected.
- Artifact merge commit f27a2db4adbb89a16331c2d0492fde97f98cea86 has 5755ecb209d56761c81befffc85e52173439cdb8 as its second parent.
- Receipt is BLOCKED and training_submission_allowed=false. Kaggle authentication succeeded, but the Phase 3 dataset is not found in the private list; no dataset or manifests were downloaded/inspected; no kernel push was attempted; no GPU training started.
- Phase 3 target remains 6,000 additional planning-supervision steps, 2,400/298/298 train/validation/test splits and 22,000 cumulative optimizer steps. No training submission is authorised.

### Immediate next actions

1. Re-query PR #25 after this documentation update and check the latest native CI.
2. Run the new dog-leg acceptance macro in an installed FreeCAD GUI against the isolated test fixture. Collect the actual FCStd file and JSON receipt, then run validate_nextai_freecad_dogleg_stair_acceptance.py. The macro has not yet been executed in FreeCAD.
3. Only after this FreeCAD receipt exists, proceed to equivalent installed-host stair acceptance for AutoCAD, Revit and BIMcraft, and complete create/edit/select/undo/save/close/reopen acceptance.
4. Continue MEP from separately created schematic/straight segments toward true connected networks with fittings, branches, endpoint graph, cross-storey continuity, clash/clearance and engineering review. Do not claim full coordinated MEP yet.
5. Complete human-reviewed, rights-cleared Phase 3 corpus, immutable manifest and SHA-256 sidecar; publish/attach the exact private Kaggle datasets and obtain a new PASS preflight before any explicit kernel submission.
6. Continue standalone Windows product work beyond CI compilation: real host discovery, embedded viewport and selection, persistent workspace state, packaging and installed-host acceptance.

No installed-host acceptance, full MEP coordination, Phase 3 corpus completion, Kaggle submission or GPU training is claimed here. No local Git clone/worktree was mounted in this execution environment; source changes and branch operations were performed through GitHub.


## Addendum — 30 December 2026, ASTER structural workflow and 4D foundation

### Source and PR state
- PR #25 remains open and draft; no merge or ready-for-review action was taken.
- ASTER implementation code head: `d7848ec7074dbbe95767466f09ea4f3fe1b567bd`; branch: `nextai-phase3-action-planning-20261228`.
- This execution used the GitHub repository APIs because no local clone/worktree is mounted. No local Git status or installed-host execution is claimed.

### Product decision implemented
- ASTER is a structural workflow and construction-planning layer within the existing NextAI workspace, not a second large structural foundation model.
- NextAI supplies the active building/document context. The user-selected external reasoning provider performs the structural calculation. ASTER enforces the design brief, result completeness, reinforcement representation, source provenance, native drawing intent and 4D construction programme.
- Supported workflow v1 covers reinforced-concrete frame/wall patterns for global framing, slab, beam, column, foundation, stair, retaining wall and connection. Building types include bungalow, two-storey/multi-storey residential, mansion/large residence, commercial and industrial. Building labels never select member sizes.
- Exact code edition, national annex/legacy justification, loads/combinations, materials, supports and measured native levels/spans are required. Foundation/retaining scopes require engineer-reviewed, source-hash-bound soil parameters.
- Two-way slab candidates require Mx+, Mx-, My+, My- with units and bottom-X, bottom-Y, top-X, top-Y reinforcement groups. Bar groups carry IDs, dia/cover/layout, distribution axis, 3D centreline geometry in mm and anchorage fields.
- External output remains `draft_unverified`; an external model cannot self-approve, certify or mark issue-for-construction. Structural completeness validation is not independent numerical verification.

### New code
- `apps/NextAI.McpServer/AsterContract.cs`: design brief and soil gates; code/provider/document binding; member pattern and reinforcement candidate validation; non-mutating native drawing-intent packing; structural sheet register; role/productivity-based CPM scheduler.
- `apps/NextAI.McpServer/Program.cs`: six MCP tools: `nextai.aster_structural_contract`, `nextai.aster_validate_design_brief`, `nextai.aster_validate_calculation_candidate`, `nextai.aster_prepare_native_drawing_intent`, `nextai.aster_build_structural_sheet_register`, `nextai.aster_build_4d_schedule`.
- `apps/ASTER/4d/build_4d_scene.py` and `aster-4d-scene.v1.schema.json`: hash-pinned host GLB import, native-element binding, schedule-driven geometry reveal, crew/equipment task cards, camera animation, optional MP4.
- `docs/aster/ASTER_PRODUCT_AND_STRUCTURAL_RULES.md`, `apps/ASTER/README.md`, `apps/ASTER/4d/README.md`, and `training/nextai/operator_phase3/ASTER_STRUCTURAL_PLANNING_CURRICULUM.v1.json`.
- `tests/nextai/test_aster_4d_scene_contract.py`; the Windows MCP stdio contract smoke now checks the negative brief, positive two-way slab candidate, four returned 3D bar paths, two-level drawing register and a role/equipment/native-element-linked schedule.
- `AGENTS.md` and root/MCP READMEs were updated to preserve ASTER scope and the no-second-large-model direction.

### Exact-head CI evidence
- Native connector workflow: https://github.com/28royalpapi/Next3D/actions/runs/52779192220 — `success`.
- Windows job `163363428244`: `success`.
- Typed host/FreeCAD job `163363427535`: `success`.\n
- Planning-supervision workflow: https://github.com/28royalpapi/Next3D/actions/runs/52779192083 — `success`.\n
- Kaggle no-submit preflight workflow: https://github.com/28royalpapi/Next3D/actions/runs/52779193494 — `success`. The receipt itself must still be read; workflow success is not an authorising receipt.\n
Windows job steps:
- Set up job: success
- Run actions/checkout@v4: success
- Run actions/setup-dotnet@v4: success
- Build standalone NextAI desktop and shared gateway: success
- Build local NextAI MCP server: success
- Smoke-test MCP stdio initialization and tool discovery: success
- Compile AutoCAD 2027 native adapter against pinned API package: success
- Compile Revit 2021–2027 native adapters against pinned API packages: success
- Post Run actions/setup-dotnet@v4: success
- Post Run actions/checkout@v4: success
- Complete job: success

### Remaining limits — do not call these complete
- ASTER's current drawing-intent tool is **non-mutating**. Actual native structural members, reinforcement solids/bar sets, tags, sections and schedules have not yet been implemented/accepted across all four hosts.
- No installed AutoCAD/Revit/FreeCAD/BIMCraft GUI acceptance, undo/read-back/save-close-reopen receipt is claimed.
- Blender manifest/contract tests are implementation evidence; an installed Blender scene render and reviewable MP4 have not yet been captured.
- Provider selection/consent must be presented by the client UI before transmitting context. This MCP layer does not call a vendor API or treat a stored boolean as proof of user consent.
- The CPM tool is not yet resource-levelled and the 4D output is a presentation scene, not a construction method statement or approved programme.

### Phase 3 / Kaggle and GPU
- Existing Phase 3 guard remains 6,000 additional planning-supervision steps (22,000 cumulative with the verified lineage), with the 2,400/298/298 split contract. It has not been widened to 30,000/35,000/40,000.
- Candidate larger budgets are unapproved until the full reviewed immutable corpus, Kaggle private-dataset listing/download, SHA-256 manifest/sidecars, independent PASS preflight and exact-recipe throughput/memory benchmark exist, followed by explicit user authorisation.
- The most recent inspected preflight receipt on a preceding source head was BLOCKED: dataset absent from the private Kaggle listing, no download or manifest inspection, no kernel push and no GPU training. Do not use GPU quota until a current receipt authorises submission.

No structural design approval, construction issue, native rebar generation, installed-host acceptance or Kaggle GPU training is claimed by this addendum.


---

## Current product direction and implementation checkpoint — 30 December 2026

**Current naming authority:** Next3D is the product and NextAI is its engineering system. Structural design and 4D construction are built into NextAI. The earlier ASTER name appears only in this historical handoff; it is not a product, separate app, model, service or top-level module. Do not reintroduce an ASTER namespace or create a second structural foundation model.

Current locations:
- Structural workflow implementation: `apps/NextAI.McpServer/StructuralDesignContract.cs`
- MCP dispatch and tools: `apps/NextAI.McpServer/Program.cs`
- Structural design and 4D product rules: `docs/next-ai/STRUCTURAL_DESIGN_AND_4D.md`
- 4D Blender scene builder: `apps/NextAI/4d/build_4d_scene.py`
- 4D schema and manifest tests: `apps/NextAI/4d/nextai-4d-scene.v1.schema.json`, `tests/nextai/test_nextai_4d_scene_contract.py`
- Structural planning curriculum: `training/nextai/operator_phase3/NEXTAI_STRUCTURAL_PLANNING_CURRICULUM.v1.json`

Current MCP tools:
- `nextai.structural_workflow_contract`
- `nextai.validate_structural_design_brief`
- `nextai.validate_structural_calculation_candidate`
- `nextai.prepare_structural_drawing_intent`
- `nextai.build_structural_sheet_register`
- `nextai.build_4d_construction_schedule`

Structural validation is now stricter than the earlier checkpoint recorded above. Every required design check must be `reported_pass` and include an evidence reference. A `reported_fail`, `not_checked`, invalid disposition, or missing evidence blocks the candidate and native drawing intent. The external model remains unapproved and cannot certify or approve itself. The CI smoke exercises both the complete two-way slab route and a deliberate failed-flexure route, asserting that no drawing intent is permitted for the failed candidate.

4D scheduling now supports optional deterministic capacity-limited earliest-feasible-start scheduling. The user must supply available crew counts and equipment capacities; NextAI does not guess resource availability. The method is a topological-order heuristic, not a globally optimized resource-constrained schedule. Activities preserve native element IDs and equipment assignments. Non-zero actual progress is user-reported, must carry an explicit UTC update timestamp, and is never inferred from planned dates. The Blender scene manifest validates progress/timestamps and the scene presents the active activity, assigned crews, plant and reported completion state.

Exact implementation/CI checkpoint before the final timestamp-validation patch: `6cea3894eced786e7e71adca86ba224d73170433`.
- NextAI native connector contract: run `52787008982`, success; both typed host/FreeCAD and Windows desktop + AutoCAD/Revit jobs succeeded. Windows smoke markers include `NEXTAI_STRUCTURAL_MCP_STRUCTURAL_AND_4D_CONTRACT=PASS` and `NEXTAI_STRUCTURAL_FAILED_CHECK_BLOCKED=PASS`.
- Planning-supervision/trainer curriculum: run `52787008903`, success.
- Blender 4D manifest contract: 9 tests passed, including GLB hash, duplicate binding/equipment, progress range/status and UTC timestamp validation.
- Kaggle no-submit preflight: run `52787009021`, completed as a workflow but its receipt status was **BLOCKED**. The private Phase 3 dataset was not found in the Kaggle private dataset list and could not be verified as published/private. No dataset was downloaded, no kernel pushed and no GPU training started. Do not claim training success or spend quota until the dataset is visible and independently verified.

Still not accepted: actual native structural-member and reinforcement creation in AutoCAD, Revit, FreeCAD and BIMCraft; real installed-app save/close/reopen receipts for structural drawings; installed Blender render and visual approval; independently verified numerical structural calculations; resource leveling beyond the documented heuristic. PR #25 remains open and draft.

## Follow-up verification — exact NextAI 4D timestamp gate and current CI

The timestamp-validation follow-up was committed in `c5b33673165cf7e380bf682390083a221c03547f`; the current PR head is `3485d5d74a34b5130ff1477f7eb8d69abf3c73e5` (documentation-only clarification after that code commit).

- Native connector workflow: https://github.com/28royalpapi/Next3D/actions/runs/52787852849 — **success** on the current PR tree.
- Windows desktop + host adapter job `163393150704`: **success**. NextAI desktop and MCP server compiled; the MCP smoke printed `NEXTAI_STRUCTURAL_MCP_STRUCTURAL_AND_4D_CONTRACT=PASS`, `NEXTAI_STRUCTURAL_FAILED_CHECK_BLOCKED=PASS`, and `NEXTAI_4D_PROGRESS_REQUIRES_EXPLICIT_UTC=PASS`.
- Typed host action handoff / FreeCAD adapter syntax job `163393151275`: **success**. The 4D scene manifest suite ran **10 tests, all passed**.
- Version builds observed in the Windows log: AutoCAD 2027 / net10; Revit 2021–2024 / net48, Revit 2025 / net8 and net10, Revit 2026 / net8 and net10, and Revit 2027 / net10. These are compile checks, not GUI acceptance.
- Planning-supervision/trainer curriculum workflow `52787852937`: **success**.
- Read-only UI capture contract workflow `52787852952`: **success** on Ubuntu and Windows.
- BIMpedia Clinic, buildingSMART Duplex four-model audit and VTT BIM4LCA source-archive index: **success**. West Riverside, WBDG two-storey MEP, the discipline-separated Duplex views and the pinned IFC source audit were still running at the time of this checkpoint; do not report those as finished.
- Kaggle no-submit preflight `52787852845`: workflow **success**, but its receipt is **BLOCKED**. The Phase 3 planning dataset remains absent from the authenticated private dataset listing and unverified as published/private. No dataset download, kernel push or GPU training occurred.

The progress timestamp gate now requires every non-zero progress value to carry an ISO 8601 UTC timestamp. A timestamp with a non-zero local offset is rejected. The Python scene validator also rejects missing timestamps for non-zero progress. These rules are covered by negative tests.

## Native structural host audit — next implementation target

The host-neutral structural candidate and reinforcement-path validator is implemented, but `PrepareNativeDrawingIntent` still returns an intent package with `native_mutation_permitted=false`. This remains the honest boundary until a host-specific compiler emits operations against exact live tools and verifies every native receipt.

A source-catalogue inspection found a promising BIMCraft route in `docs/next-ai/catalogs/BIMCRAFT_NATIVE_COMMANDS.v1.json`: commands `beam`, `column`, `floor`, `footing` and `reinforce` are described as undoable native edits. The `reinforce` command description says it creates native `rebar` elements for beam, column, footing and floor hosts, with distinct bottom/top/directional groups, bar diameter/spacing/cover/anchorage inputs, and returned native IDs/weight/notes.

This is **source-catalogue evidence, not live execution acceptance**. The MCP server must still observe the connected BIMCraft command catalogue and callable native tool schemas, verify registration as an undoable edit, map a reviewed structural candidate into exact command arguments, route them through one local approval sequence, and read back the created rebar IDs/host associations/geometry. Do not infer live capability from a checked-in catalogue alone. Revit, FreeCAD and AutoCAD also need their own explicit structural-member and rebar operation paths; generic primitive solids are not a substitute for semantic reinforcement or a rebar schedule.

Current branch after this handoff update is a documentation checkpoint only; the implementation and CI evidence remain those in the preceding sections.

## Addendum — 30 December 2026, 30,000-step Phase 3 candidate

### Checkpoint and proposal
- PR #25 remains OPEN and DRAFT. Do not merge or mark ready for review.
- Branch: `nextai-phase3-action-planning-20261228`; exact source checkpoint for this addendum: `09b12b8ffb6fd09f3b6124d7f441a0ae465d81f9`. Re-query current head and CI before continuing.
- Added `training/nextai/operator_phase3/phase3_training_30000_candidate.v1.json`: 30,000 additional optimizer updates across ten stages: tool/workspace grounding 1,500; architecture reconstruction 4,500; architectural edits 3,000; structural workflow/detailing 7,500; electrical 2,250; plumbing 2,250; HVAC/coordinated MEP 3,750; mechanical parts 3,000 (AutoCAD/FreeCAD only); edit/undo/recovery/persistence 1,250; integrated engineering tasks 1,000.
- Candidate corpus target is 12,000 train + 1,500 validation + 1,500 held-out test records (15,000 total). These records and reference groups are not yet assembled/reviewed; quota counts are targets only.
- User's desired GPU split is 20,000 updates during the reported 19-hour current quota window, then 10,000 after the Jan 2 quota reset. This is not a speed guarantee. First benchmark the exact T4 recipe (steps/sec, VRAM, data wait and checkpoint cost), then prove checkpoint/resume. The 19h and later 30h windows are separate; do not add them together.
- Active `phase3_training_budget.v1.json` and the existing 6k notebook remain at 6,000 additional steps / 22,000 cumulative. The 30k candidate does not change that guard and is not a Kaggle submission instruction.

### Required learning coverage
- Architecture: rooms, walls, topology, door/window distinction from symbols/host/category/dimensions, hosted openings, floor-plan reconstruction, resizing an existing window and moving a door while preserving unaffected geometry.
- Electrical: lights, switches, outlets, panels/distribution boards, circuits, cable/conduit routes, earthing and schedules.
- Plumbing: hot/cold water, sanitary/waste/vent, drainage, rainwater/site drainage, fixtures, risers, valves, source-supported pipe sizes/slopes and schedules.
- Mechanical: HVAC plant, ducts/fittings, dampers/diffusers, pipework, access/clearance, multi-storey coordinated MEP.
- Mechanical parts: dimensioned 2D/3D part/assembly operations, sections, datums, holes, slots, radii, chamfers, fillets, solids and tolerances (AutoCAD/FreeCAD scope).
- Structural: bungalow, multi-storey G+1 to G+5, cantilevers, foundations, columns, beams, slabs, roof system, stairs, load path, code selection, reinforcement and member-specific drawing schedules.

### Structural workflow safeguards and contracts
- Added `structural_calculation_request.v2.schema.json`: explicit `storeys_above_ground` (0–5), `storey_count` (occupied floor levels including ground) and exact source-backed `occupied_floor_level_ids`. The validator enforces `storey_count = storeys_above_ground + 1`.
- Bungalow = one occupied ground level, zero upper storeys; ground-bearing slab where evidenced; roof slab or framed roof separately identified; no invented intermediate suspended slab; ceiling/reflected ceiling is not structure.
- Multi-storey = occupied upper floor levels each map to a source-confirmed suspended slab or explicitly documented alternative structural system. Ground + First + Second means two upper storeys and three occupied levels. Members and load path remain level-specific.
- Cantilever requires free edge, restraint/support/backspan, anchorage/development, externally calculated top reinforcement, bending/shear and deflection/serviceability evidence.
- Reinforcement outputs cover slab main/distribution and applicable top/bottom X/Y bars; beam top/bottom bars plus links/stirrups; column longitudinal bars plus ties/confinement; foundation reinforcement/starters/dowels; cover, laps, anchorage/development, bar marks, diameter, spacing, sections and bar-bending schedule.
- Local NextAI prepares source-backed member-specific requests under the exact selected standard/edition/National Annex. The user-selected external solver performs numerical calculation; transmission requires explicit user consent.
- Added `structural_calculation_result.v1.schema.json` and `validate_structural_calculation_result.py` to check request/source/provider/code binding, every requested member/output, units, checks, reinforcement fields, drawing sheets/BBS and hash-bound independent engineer approval.
- The result validator checks completeness/provenance only; it does not prove mathematical correctness or certify a design. External solver and NextAI cannot self-approve. A reviewed result may enable a proposed native drawing plan, not automatic native mutation.
- Candidate structural sheet coverage includes foundation, column, beam, slab, roof framing/roof slab, reinforcement details, sections/details, BBS and general notes; non-applicable sheets require an evidence-based reason.

### Current implementation boundary
- Implemented in the active 6k planning path: structural request orchestration, v2 schema/storey validation, code profile rules, structural result schema and result completeness validator, structural request SFT metadata/consent/hash checks.
- Still missing for the 30k candidate: candidate-specific dataset validator; full SFT builder for all eleven families; reviewed 15,000-record source corpus; structural result-to-host detailing action-plan training bridge; separate 30k notebook and checkpoint/resume receipt.
- No real external solver run or independently checked numerical calculation was produced in this session. No actual native structural/rebar drawing was executed or accepted in AutoCAD, Revit, FreeCAD or BIMCraft.

### CI / Kaggle evidence
- On an earlier 9f7e candidate commit, planning CI failed because the candidate test used the wrong JSON key for the active 6k guard. The actual key is `current_active_phase3_additional_step_guard`; the test has been corrected. Prior planning tests recorded 19 dataset tests, 15 structural request tests and 10 external-result tests passing; the candidate test failed only on that key.
- On an earlier completed Kaggle preflight, Kaggle account authentication passed, but the current 6k Phase 3 dataset was not found in the authenticated private dataset list. Receipt was `BLOCKED`; no download/manifest check, kernel push or GPU training occurred.
- At last exact-head observation (`09b12b8...`), planning CI was queued and Kaggle preflight pending; other source-audit, native connector and UI jobs were queued/in progress. Re-query exact head and open the preflight artifact's receipt. A green workflow is not a green dataset authorization.
- 6k notebook source pin at this checkpoint: `911118efe0c3f313ad5375685fc9922ba36769a7`; its CPU preflight includes structural request/result/candidate tests. It is not the 30k notebook.

### Next steps
1. Re-query PR #25 and exact-head checks; inspect the corrected candidate test and Windows/native jobs.
2. Implement candidate-specific dataset validation and SFT for all eleven families, preserving split isolation, source rights, hashes, human review and exact live host schemas.
3. Connect independently reviewed external structural results to a separate structural-detailing action-plan family.
4. Collect and review the full 15,000-record corpus; do not substitute the old 2,400/298/298 package.
5. Build a separate 30k notebook; run no-optimizer multimodal smoke, timed T4/VRAM benchmark, checkpoint/resume proof and a fresh private Kaggle dataset preflight.
6. Only with all gates passed and explicit user authorisation submit the 30k run. Do not spend quota on an absent/incomplete corpus.
7. Keep Windows standalone NextAI, real four-host execution and installed-host acceptance active alongside training preparation.

No 30k training, GPU quota consumption, structural design approval or native structural drawing acceptance is claimed here.


## Addendum — 30 December 2026, 30k candidate quota and structural regression coverage

- Follow-up test commit: `5417318f1390d493880aa3d17a804908fd11ac0b`.
- Added three regression checks to `tests/nextai/test_phase3_30000_candidate.py`:
  - the requested 20,000 + 10,000 split totals exactly 30,000 and preserves separate quota windows plus checkpoint/resume requirements;
  - per-host optimizer-step allocations total 30,000 (AutoCAD 10,956; Revit 9,454; FreeCAD 5,546; BIMCraft 4,044);
  - structural curriculum explicitly covers bungalow slab rules, multi-storey level/load-path understanding, cantilever anchorage and reinforcement schedule mapping.
- Recomputed the candidate JSON stage arithmetic directly: all 10 stages are contiguous and their host allocations equal each stage's step count; total = 30,000.
- Exact-head planning-supervision workflow for this test commit: https://github.com/28royalpapi/Next3D/actions/runs/52827237849 — queued at this checkpoint. Do not call these tests passed until the run completes.
- PR #25 remains open and draft. The 30k JSON remains a candidate only. Active 6k guard is unchanged. No 30k notebook, reviewed 15,000-record dataset, candidate-specific SFT builder, Kaggle PASS receipt or GPU submission exists yet. No GPU quota has been spent by this work.
- The user's intended 19-hour current quota and separate 30-hour Jan 2 window remain a desired 20k/10k split, not a throughput promise. The actual run must first prove the exact training recipe, data pipeline, T4 throughput/VRAM and checkpoint-resume behaviour. If the source corpus or preflight remains blocked, do not launch merely to consume quota.


## Addendum — 31 December 2026, Phase 3 candidate contract checks and structural CI repair

### Exact repository checkpoint
- PR #25 remains open and draft. Do not merge or mark ready for review.
- Branch: `nextai-phase3-action-planning-20261228`.
- Latest observed head: `5b64db005f1728958c8e741068e2f81eb4a10375`.
- Latest planning-supervision run on that exact head: https://github.com/28royalpapi/Next3D/actions/runs/52896505553 — **success**.
- The run compiled the trainer/planning utilities, recomputed the approved reference-image hash audit, ran the planning/structural/candidate/curriculum tests, executed the 30k candidate contract validator, and completed its test job without failure.
- The exact-head native connector workflow was not rerun by these Python/test-only commits. An earlier native connector run on the preceding source head was cancelled; no new Windows/native success is claimed here.

### Changes in this implementation slice
- Fixed the structural request test fixture to state beam top/bottom bars and shear links as separate required outputs. The production validator remains strict.
- Corrected the trussed-roof regression assertion to match the validator's precise fail-closed response.
- Corrected the framed-roof result test so that after deliberately removing the stability check it also updates the connection group's check reference. The test now reaches the intended resistance/stability gate instead of failing first on a dangling check reference.
- Added `training/nextai/operator_phase3/validate_phase3_30000_candidate_contract.py`. It checks the ten-stage contiguous 30,000-update schedule, all four host allocations, all eleven family/host allocations, exact 12,000/1,500/1,500 record and 3,125/395/395 group targets, quota-window arithmetic, the 20,000 + 10,000 plan, source-family host scope, structural bungalow/cantilever coverage, discipline code-basis policy and the unchanged 6,000 active guard.
- The validator's receipt is deliberately named `CANDIDATE_CONTRACT_PASS_NOT_DATASET_READY`. It never authorizes training. It explicitly reports the four remaining workstreams: candidate dataset validator, all-eleven-family SFT builder, 30k Kaggle notebook/checkpoint-resume receipt, and reviewed source records/images.
- Added `tests/nextai/test_phase3_30000_candidate_contract.py` with eight checks, including negative tests for changed stage boundaries, bad host arithmetic, incorrect group quotas, unsupported host allocation for mechanical parts, changing the 6k guard, unsafe quota-window changes and attempted candidate promotion to launch-authorized.
- Updated `.github/workflows/nextai-phase3-planning-supervision.yml` to compile and run the new candidate contract validator and its tests.

### Kaggle preflight — still blocked
- Latest observed no-submission preflight on the preceding source commit: https://github.com/28royalpapi/Next3D/actions/runs/52896412110 — workflow success only.
- Its uploaded receipt (artifact `18301159317`) states `status=BLOCKED`, `training_submission_allowed=false`, and records that the private Phase 3 dataset was not verified/published, was not downloaded, and no kernel push or GPU training was started.
- That preflight was for the existing 6,000-step path (2,400 / 298 / 298), not the proposed 30,000-step candidate. It does not authorize either training path.
- Do not spend GPU quota until the intended corpus is published/attached and the correct path's dataset manifest and preflight pass. Do not treat a successful preflight workflow as a passing receipt.

### Still missing for the 30,000-step candidate
1. Build and independently test the actual candidate dataset validator (not just this candidate-budget contract validator).
2. Connect the 11 family labels to reviewed source-group records, code-basis evidence, correct host capability/tool schemas and structural request/result/detailing records.
3. Build the separate 30k SFT converter and candidate trainer integration; the existing 6k SFT/training path must remain unchanged.
4. Assemble the 15,000 reviewed records and 3,915 reference groups; current numbers remain targets, not collected data.
5. Prepare the separate 30k notebook, run image-conditioned no-optimizer smoke, benchmark actual T4 steps/second and peak VRAM, and prove checkpoint/resume across the 20k / 10k quota windows.
6. Obtain the exact candidate dataset's independent Kaggle preflight PASS before any explicitly authorised launch.

No training was submitted, no GPU hours were consumed by this work, no numerical structural calculation was generated, and no native structural reinforcement drawing was executed or accepted.


## Addendum — 31 December 2026, 30k candidate SFT and 6k preflight boundary repair

### Exact implementation checkpoint
- Branch: `nextai-phase3-action-planning-20261228`; PR #25 remains open and draft.
- Latest implementation commit at this addendum: `28b1e6731436028d6e4c696cd7caaf8d7d1e28de`.
- The earlier handoff list saying the 30k dataset validator and all-family SFT builder were not implemented is stale. They now exist:
  - `validate_phase3_30000_candidate_dataset.py` with a dedicated candidate record schema, manifest schema, source-rights/review checks, reference-group host pairing and split isolation, family-specific topology/system/structural checks, code-basis checks, and immutable manifest verification.
  - `prepare_phase3_30000_candidate_sft.py` with a separate multimodal SFT conversion for all eleven task families, preservation of reference drawing images and host UI observations, and a separate immutable SFT manifest. It revalidates the complete source manifest before conversion.
  - Tests: `test_phase3_30000_candidate_dataset.py` and `test_phase3_30000_candidate_sft.py`.
- This is implementation, not a populated corpus. The 15,000 reviewed records and 3,915 groups are still not assembled; no full candidate dataset/SFT PASS receipt exists.

### Latest CI failures inspected and code changes made
- Planning run on `8baae4af53a5d9b58cf20b505c7dc61f03802a41`: https://github.com/28royalpapi/Next3D/actions/runs/52901155036 — **failure** in the SFT test group. The 19 candidate-dataset tests passed. The SFT test group had two fixture errors:
  1. structural-detail prompt fixture only supplied a request ID, while the prompt builder correctly requires the full v3 structural request context;
  2. one manifest-precondition test placed its output directory inside the source directory, so the builder correctly rejected overlapping paths before reaching the missing-manifest assertion.
- Fixed the structural-detail fixture to carry the required project, source, slab, roof, code, load, site and provider context; corrected the source/output test paths to be disjoint.
- Added `_validate_sft_row_safety` and tests so every serialized SFT row must have structural request/detail flags matching its family. Structural requests must stay unsubmitted and consent-not-granted with no calculation results/actions; structural-detail rows must retain the user-authorised receipt, external result, independent-review status and proposal-only execution boundary. Non-structural families cannot carry structural result/receipt/plan artifacts.
- Follow-up commits: `6de976cbc637bfa3ae86ceb289db58be32a2dd2c`, `cb48c9ddc6225f01540c802f805b6099db0e48c0`, `5ff3f9036817ce7a970696c84498203be66b1da9`.

### Kaggle preflight pin correction
- The no-submit 6k Kaggle preflight on head `8baae4a...`: https://github.com/28royalpapi/Next3D/actions/runs/52901164650 — **failure before Kaggle authentication/dataset inspection**.
- Exact cause from the job log: `PINNED_PHASE3_SOURCE_FILE_CHANGED: training/nextai/operator_phase3/phase3_training_30000_candidate.v1.json`. The active 6k notebook pins an older immutable source commit; the newly added 30k candidate is not an input to that 6k notebook and must not be compared as if it were part of the older pinned snapshot.
- Removed only the 30k candidate JSON and its candidate-contract validator from the 6k notebook's immutable source-file comparison. The 6k notebook's own training code, 6k budget, source/adapter lineage, and required pinned files remain checked. The separate 30k candidate contract and dataset/SFT validators remain separate gates; this is not a training-budget relaxation.
- Workflow change commit: `28b1e6731436028d6e4c696cd7caaf8d7d1e28de`.
- Re-run the no-submit preflight and inspect its receipt. Until the private dataset lookup and full manifest check pass, Kaggle remains blocked and no training may be submitted.

### Native/Windows evidence at the prior exact head
- On head `8baae4a...`, typed host-action handoff + FreeCAD adapter syntax job passed: https://github.com/28royalpapi/Next3D/actions/runs/52901164663/job/163776326588.
- Windows NextAI desktop + AutoCAD/Revit compilation was cancelled before compilation completed: https://github.com/28royalpapi/Next3D/actions/runs/52901164663/job/163776326274. Do not report Windows/native compilation as green from this run.
- Read-only UI capture contract passed on Windows and Ubuntu; the buildingSMART Duplex four-model audit passed; source audits and other native jobs were queued/in progress. These do not constitute installed-host GUI acceptance.
- No live BIMCraft reinforcement/rebar execution or native structural drawing receipt is claimed. `StructuralDesignContract.PrepareNativeDrawingIntent` still returns a proposal with `native_mutation_permitted=false`; exact live host tools and real native read-back remain required.

### Current next gates
1. Confirm the rerun planning-supervision workflow passes after the SFT fixture and row-safety fixes.
2. Confirm the rerun 6k Kaggle preflight proceeds beyond the stale-candidate pin check; read its actual private dataset and manifest receipt. Do not push a kernel or start training.
3. Re-run Windows desktop/MCP and AutoCAD/Revit compilation to replace the cancelled job with an actual result.
4. Continue host-specific structural detailing from exact live tool schemas, beginning with BIMCraft command catalogue discovery and semantic rebar mapping; keep the mutation gate closed until local approval and native read-back are implemented.
5. Keep the 30k corpus targets distinct from records actually collected. No training readiness claim until 15,000 reviewed records / 3,915 groups validate and the separate 30k SFT package verifies.

No GPU quota was consumed by these code changes. No 30k training was submitted. The active 6k guard remains unchanged.


## Addendum — 31 December 2026, separate 30k candidate dataset and SFT pipeline

- This work remains on PR #25, branch `nextai-phase3-action-planning-20261228`. Live branch head at handoff update: `2f140e1a7ed629a471a24025704ea69404cb307a`. PR remains `OPEN` / draft; do not merge or mark ready.
- Added a strict 30k candidate record schema and separate validator at `training/nextai/operator_phase3/phase3_training_30000_candidate_record.v1.schema.json` and `validate_phase3_30000_candidate_dataset.py`, plus a write-once manifest schema/builder. This is separate from the active 6k dataset path.
- Candidate records require source-use authorization, per-record reviewer artifact hash, exact host/version live capability catalogue, source image hashes, confirmed requirements, and planning-only evidence. Paired host records share the same drawing/requirements bytes; their actual host UI screenshots are separate, independently captured evidence.
- The candidate validator checks source provenance/split isolation, family/host pairing, code-basis selection, architecture openings and room/wall topology, existing-window/door edits and preserved elements, electrical/plumbing/HVAC component graph connectivity, source-backed pipe diameter/slope or clarification, controlled mechanical-part scope, undo/recovery evidence and structural request/result/detail-plan chains.
- Structural coverage is evaluated from request payloads, not only curriculum labels: bungalow vs multi-storey, G+0 through G+5, no invented intermediate bungalow slab, confirmed roof system, cantilever/support evidence, per-split bungalow/multistorey ratios, cantilever minimum and roof-system diversity. Structural result validation additionally ties every member reinforcement bar group to the correct BBS mark/member/diameter/quantity/type and requires reinforcement, BBS and general-notes sheets.
- Added a separate user-consent/transmission receipt. The structural request itself remains `not_granted`; the receipt binds exact request/source/provider/model, authorization timestamp/artifact, sent/received times, raw provider response hash and normalized structural-result hash. Native drawing plans bind to that receipt and remain proposals; no external solver transport or consent UI is yet connected.
- Added the separate 30k multimodal SFT builder at `prepare_phase3_30000_candidate_sft.py`, output manifest schema, read-back verifier and tests. It requires a complete immutable 15,000-record/3,915-group candidate manifest before conversion, preserves image bytes and per-host UI observations, embeds host schemas/nested drawing contracts/project-selected code-basis context, and treats structural requests and reviewed structural drawing proposals as separate target types.
- Planning-supervision records are non-mutating: `planning_disposition.mutation_permitted` is false in the record schema and validator, even when a native action is proposed. The SFT read-back verifier enforces the same rule on generated completions.
- Candidate readiness now records the dataset schema/validator, manifest schema and separate SFT builder as implemented. The full reviewed corpus is still not assembled. The separate 30k training notebook/checkpoint-resume receipt is still outstanding.
- Latest exact-head CI must be re-queried before relying on any prior result. Earlier planning runs exposed and prompted fixes for stale status assertions, UI-image/shared-bundle conflation, JSONL newline encoding and fixture mutation flags. Do not call the latest tests green until the current branch-head workflow finishes.
- The existing 6k notebook and 6,000-step target remain separate and unchanged. Its immutable SOURCE_COMMIT was refreshed during the work, but later candidate-contract/schema/SFT updates may have made that pin stale again; compare every listed preflight source file against the pinned commit and refresh it only after the 30k contract files stop changing. Kaggle preflight and private dataset visibility must pass before any submission.
- No 30k corpus manifest PASS, 30k SFT output, candidate notebook, timed T4 throughput/VRAM benchmark, checkpoint-resume proof, GPU submission, external structural calculation or native structural drawing acceptance is claimed. The 20,000 + 10,000 quota-window split remains a benchmark-dependent target. Active 6k guard unchanged.


## Addendum — 31 December 2026, verified CI reruns after SFT and preflight repairs

- Planning-supervision workflow: https://github.com/28royalpapi/Next3D/actions/runs/52901405665 — **success** on code head `5ff3f9036817ce7a970696c84498203be66b1da9`.
- Its job log shows 13 unittest groups, **154 tests total, zero failures and zero errors**. This includes 19 candidate dataset tests, 10 candidate SFT tests (including the new structural family-flag boundary test), 8 candidate contract tests, structural request/result tests, code-basis tests, native drawing-plan tests, MEP/architecture curriculum tests, notebook syntax and multimodal smoke-gate tests.
- Kaggle no-submit preflight: https://github.com/28royalpapi/Next3D/actions/runs/52901448964 — workflow **success** on code head `28b1e6731436028d6e4c696cd7caaf8d7d1e28de`; importantly, the stale 30k-vs-6k pinned-source mismatch is gone. The actual uploaded receipt is still **BLOCKED**: Kaggle authentication succeeded, but `phase3_dataset_private_list_verified=false`, `phase3_dataset_downloaded=false`, and the blockers are `PHASE3_DATASET_NOT_FOUND_IN_KAGGLE_MYPRIVATE_LIST` and `PHASE3_DATASET_NOT_VERIFIED_AS_PUBLISHED_AND_PRIVATE`. No kernel push or GPU training occurred. Artifact: https://github.com/28royalpapi/Next3D/actions/runs/52901448964/artifacts/18303367228.
- Exact pin comparison: all 21 remaining source files in the active 6k notebook's immutable source list were fetched at pinned commit `299f32c0fe56ab7e65e4ea25259bd019f3192ada` and the current branch and were byte-identical. The two 30k-only candidate files were correctly removed from that 6k source list. This confirms the pin correction does not relax any active 6k pinned file.
- Windows/native connector workflow attempt 2: https://github.com/28royalpapi/Next3D/actions/runs/52901448941 on code head `28b1e6731436028d6e4c696cd7caaf8d7d1e28de`. At the time of this handoff, standalone desktop build, MCP server build, MCP stdio/tool-discovery smoke and AutoCAD 2027 adapter compilation had passed; Revit 2021–2027 adapter compilation was still running. The separate typed host/FreeCAD job was cancelled by workflow concurrency after its test steps had succeeded; do not report the overall native connector workflow as green yet.
- PR #25 remains open/draft. The current branch head may be a later documentation-only commit; refresh exact-head checks before claiming status.

### Current hard blockers
- The 15,000 reviewed 30k candidate records and 3,915 paired reference groups are not yet assembled. Dataset/SFT validators and converter are implemented and tested, but no full candidate manifest or SFT PASS exists.
- The 30k-specific trainer mode and separate 30k Kaggle notebook/checkpoint-resume receipt are still not implemented.
- The current 6k private Kaggle dataset is still absent from the authenticated private dataset list; no 6k or 30k training may be submitted on this evidence.
- Revit compile result is pending at this checkpoint. Installed-host GUI acceptance and real create/edit/undo/save/reopen receipts remain separate and unproven.
- No GPU quota was used by these changes.


### Windows compile completion — 31 December 2026
- The Windows NextAI desktop + AutoCAD/Revit adapter job in run attempt 2 completed **successfully**: https://github.com/28royalpapi/Next3D/actions/runs/52901448941/job/163777529047.
- Verified steps: standalone NextAI desktop/shared gateway build, local NextAI MCP server build, MCP stdio initialization and tool discovery smoke, AutoCAD 2027 adapter compilation, and Revit 2021–2027 adapter compilation. This is compile/smoke evidence, not installed AutoCAD/Revit GUI acceptance or native drawing acceptance.
- The typed host action handoff + FreeCAD syntax job was cancelled by concurrency despite its test steps completing successfully. It has been explicitly rerun in attempt 3 (job ID `163778102337`) and was queued at this update. Wait for its actual conclusion before reporting the overall native connector workflow green.


## Addendum — 31 December 2026, BIMCraft reinforcement-detail read-back increment

- The source was pinned to BIMCraft commit `e589172ce701d087185d8e83b665591dda675a1f`. The live `rebar_detail` edit creates member detail views from bars already present in the BIMCraft model. Its result includes the view ID, member host ID, and bar-set marks, diameters, counts, spacings, cut lengths, tags and exact native bar IDs.
- The separate `steel_list` command is documented upstream as read-only (`undoable=false`, “Reads the project; changes nothing”) and returns rows grouped by host and mark with diameter, count and native bar IDs.
- NextAI adds a local typed contract for the supported `rebar_detail` argument subset and validates that the running host still advertises the same undoable edit. This local schema is derived from the pinned source; it is not claimed as an upstream-published JSON Schema.
- After creating a detail, the adapter reads the returned native view sets and compares each host/mark group against the read-only steel list by diameter, count and exact native bar IDs. The command is blocked from the generic multi-command script batch path so this read-back cannot be bypassed.
- This increment draws details from existing reinforcement only. It does not create bars, calculate or size reinforcement, approve a code check, or perform save/close/reopen. The full external-calculation-result-to-`reinforce`/`rebar` mapping and real BIMCraft GUI acceptance remain outstanding.



## Addendum — BIMCraft reviewed external-result to native reinforcement proposal compiler

- Added a separate sidecar-driven compiler for the first BIMCraft native reinforcement subset: a simple rectangular beam with exactly one full-member longitudinal top group, one full-member longitudinal bottom group and one uniform closed stirrup group.
- The compiler reruns request/result/transmission validation, binds the layout to exact provider run and source/result hashes, verifies the independently reviewed sidecar hash, and binds the target to an immutable BIMCraft model/document manifest and member-geometry fingerprint.
- It mirrors BIMCraft's pinned beam geometry rules to check row spacing from beam width, cover, stirrup and main-bar diameters; uniform stirrup station count and maximum pitch; straight bar cut lengths; and rectangular stirrup perimeter length. The output only proposes BIMCraft's reinforce command. It never calculates member resistance or authorizes/execut es a native mutation.
- Every external bar mark must map once to a BBS row and native reinforcement layer. Segmented support/span bars, cantilevers, bent/hooked bars, distribution/skin reinforcement, non-uniform end stirrups and all non-beam members are rejected by this first compiler.
- The proposal requires native reinforcement-detail creation plus read-only steel-list comparison and rollback on any mismatch. C# reinforce execution, actual BIMCraft live model extraction, installed GUI verification and save/close/reopen acceptance remain open.


## Addendum — 31 December 2026, model-independent playbooks and 30k candidate checkpoint integrity

This addendum records the implementation and exact CI evidence on PR #25 head `385541d0354ac7da009e5a9960d58c5007832595`. It supersedes the earlier statements in this handoff that the separate 30k candidate trainer mode and notebook did not exist. Re-fetch the live PR head and Actions before relying on this checkpoint.

### Shared engineering rules are Next3D system resources, not student-model weights

- Added `apps/NextAI.McpServer/EngineeringPlaybookCatalog.cs` and read-only MCP tool `nextai.get_engineering_playbook`.
- The tool supports `architecture`, `structural`, `electrical`, `plumbing`, `hvac_mep`, `mechanical` and `all`.
- It supplies the installed versioned cross-discipline curriculum, structural planning curriculum, common operator contract, shared verification requirements, project-selected discipline code profiles and nested native-tool payload contracts.
- The returned playbook explicitly declares `reasoning_mode_independent=true`, `requires_nextai_model_weights=false` and `external_model_download_required=false`.
- The playbooks are embedded as application/MCP server resources. They are not model tensors, are not merged into external-model weights, and do not require a user to download the local Qwen3.5 NextAI student.
- A supported external reasoning client must connect to the user's Next3D MCP server and call `nextai.get_engineering_playbook` for the task discipline. That call returns the same rules available to local reasoning. This is a live MCP tool path, not a claim that arbitrary external models can access a user's local app without a connection.
- Structural responsibility remains separated: Next3D/local NextAI identifies source context, prepares a structured external calculation request and validates result completeness/provenance; the selected external calculation model performs numerical design; an independent qualified engineer reviews. NextAI does not perform or self-approve the numerical structural design.
- The playbook tool is read-only guidance. It does not grant native execution authority, approve a calculation, transmit project data, or mutate a drawing. The active host's live schemas, local approval and native read-back gates remain mandatory.
- Added `tests/nextai/test_nextai_shared_engineering_playbook.py` and a real Windows MCP stdio smoke call. The smoke initializes as an external reasoning client, calls the structural playbook and checks the model-independent, external-calculation and local-approval boundaries.

### Separate 30,000-step candidate trainer and 20k/10k checkpoint handoff

- The candidate mode is distinct from `--phase3-planning` and the original native-execution `--phase3` mode. The active Phase 3 planning budget remains exactly 6,000 additional steps. No change was made to that guard.
- The candidate plan remains 30,000 additional updates from the verified Phase 2 final adapter (Phase 1 6,000 + Phase 2 10,000 = 16,000 prior cumulative; candidate final cumulative target = 46,000).
- The candidate-specific step gate enforces a 100-update T4 throughput pilot, a first window targeting absolute Trainer `global_step=20,000`, and a second continuation targeting absolute `global_step=30,000`. The second window is not a fresh 10,000-step run. The gate also supports resuming an interrupted first or second window to its same absolute target; it rejects a checkpoint at/after 30,000.
- Added a write-once checkpoint receipt and SHA-256 sidecar. The receipt binds the exact global step, source candidate manifest hash, prepared SFT manifest hash, candidate profile hash, and SHA-256 of each checkpoint file. Required state includes Trainer state, optimizer, scheduler, RNG, adapter config and adapter weights. A deterministic checkpoint-tree digest binds the complete file inventory.
- Before Trainer restores a 30k checkpoint, the trainer rechecks the receipt sidecar, dataset/profile lineage, exact step, file inventory and every file hash. Changing optimizer, scheduler, RNG or adapter bytes blocks continuation.
- Candidate checkpoint callbacks write receipts for saved checkpoints; the final candidate result includes the checkpoint receipt and final adapter config/weight fingerprint. This is code and test evidence; no real Kaggle 20,000-step checkpoint has yet been produced.
- Added tests for changed optimizer/adapter/RNG bytes, incorrect dataset/profile lineage, missing scheduler/adapter state, exact 20k+10k total and allowed interrupted-window resumes.

### Separate Kaggle notebooks

- Added a separate CPU-only, private preflight notebook: `training/nextai/kaggle-operator-phase3-30000/nextai_phase3_30000_preflight.ipynb`. Its metadata has `enable_gpu=false`. It pins trainer/validator code to immutable commit `14bab8fcfe775535fdb7735ccf10757134e21564`.
- The CPU preflight verifies the unchanged 6k guard, candidate 30k/20k+10k plan, distinct source/SFT dataset roots, source and SFT write-once manifests and sidecars, exact 15,000/3,915 coverage and 12,000/1,500/1,500 splits, source rights/reviewer evidence, source/SFT hashes, all image bytes, family coverage, and the Phase 2 adapter/result/config provenance. It does not load model weights or CUDA, create an optimizer, submit a Kaggle kernel, or start training. Its receipt always keeps `training_submission_allowed=false`, `kernel_push_attempted=false` and `gpu_training_started=false`.
- The separate GPU/T4 notebook remains `training/nextai/kaggle-operator-phase3-30000-candidate/nextai_phase3_30000_candidate.ipynb`. Its default is `TRAINING_STAGE="preflight"` and `TRAINING_APPROVED=False`; it has explicit throughput-pilot, first-window and second-window stages. It now verifies checkpoint-tree receipts before resume and after training, and is pinned to the receipt-aware trainer source commit above.
- The candidate source and SFT package are not yet assembled and published, so neither notebook should be treated as training-ready. No Kaggle dataset IDs have been invented or attached.

### Preserve the existing 6,000-step Kaggle guard

- The original 6k Phase 3 Kaggle preflight failed after `train_nextai.py` changed for the separate 30k mode: its old immutable source pin still pointed to an older trainer byte stream. This was a source pin issue, not a reason to loosen the 6k budget.
- Compared all 21 files checked by the 6k Kaggle preflight between immutable commit `14bab8fcfe775535fdb7735ccf10757134e21564` and the updated branch. The 21 pinned files were byte-identical; changes after that commit were the new notebooks, tests and workflow filters.
- Updated the 6k notebook `SOURCE_COMMIT` and its regression-test expectation to `14bab8fcfe775535fdb7735ccf10757134e21564`. The active 6k budget remains `planned_additional_steps=6000`, with its 22,000 cumulative target after the verified 16,000-step Phase 1/Phase 2 lineage.

### Exact CI evidence at PR head `385541d...`

- Planning-supervision and trainer curriculum run [52918081251](https://github.com/28royalpapi/Next3D/actions/runs/52918081251): **PASS**, job `163831361444`. This includes the 30k checkpoint-integrity tests and the CPU-only / GPU notebook tests. The 30k training-mode group ran 17 tests; the candidate notebook group ran 9 tests; both reported `OK`.
- Native connector run [52918081283](https://github.com/28royalpapi/Next3D/actions/runs/52918081283): **PASS**, both jobs completed successfully:
  - Windows desktop, MCP server, external structural playbook smoke, AutoCAD and Revit adapter version builds: job `163831397970`.
  - Typed host handoff and FreeCAD adapter syntax: job `163831397325`.
- The Windows log explicitly reported `NEXTAI_EXTERNAL_REASONER_SHARED_STRUCTURAL_PLAYBOOK=PASS`. Desktop/MCP, AutoCAD and Revit builds succeeded. Nullable-reference compiler warnings remain; they are not build failures.
- Live UI capture contract run [52918081336](https://github.com/28royalpapi/Next3D/actions/runs/52918081336): **PASS**.
- BIMpedia Clinic source audit [52918081244](https://github.com/28royalpapi/Next3D/actions/runs/52918081244), buildingSMART Duplex source audit [52918081721](https://github.com/28royalpapi/Next3D/actions/runs/52918081721), and VTT BIM4LCA archive index [52918081256](https://github.com/28royalpapi/Next3D/actions/runs/52918081256): **PASS**. These are source audit/archive receipts, not admission of new positive training records or complete MEP bundles.
- Kaggle no-submit preflight [52918081249](https://github.com/28royalpapi/Next3D/actions/runs/52918081249): workflow **PASS**, but its actual receipt is **BLOCKED**. Kaggle authentication passed; the existing 6k Phase 3 dataset was not found in the authenticated private dataset list and was not verified/downloaded. The receipt kept `training_submission_allowed=false`, `training_kernel_push_attempted=false` and `gpu_training_started=false`.
- These CI runs do not constitute installed-host drawing acceptance. AutoCAD, Revit, FreeCAD and BIMCraft real create/edit/undo/save/close/reopen and read-back acceptance remains separate.

### Remaining hard blockers — do not mark complete

1. Assemble the actual 15,000 individually reviewed candidate records and 3,915 source reference groups, with fully verified rights, reviewer evidence, host pairing, original drawings and image assets. The quota counts are not populated data.
2. Build the immutable candidate source manifest and SFT package, run the CPU-only notebook against both published private datasets and obtain a complete verified input receipt. Neither candidate dataset is currently published/attached.
3. The existing 6k private Kaggle planning dataset is also still missing from the authenticated private dataset list. The successful preflight workflow is not a PASS dataset receipt.
4. Run a real image-conditioned T4 throughput pilot only after the dataset/lineage preflight and separate authorization. No GPU quota was consumed by this work.
5. Produce a real 20,000-step checkpoint bundle with its optimizer/scheduler/RNG/adapter receipt, and then prove the 30,000 absolute-step continuation from that exact bundle. Tests currently validate the receipt mechanism with fixtures; there is no real 20k/30k training checkpoint yet.
6. Complete actual structural reinforcement creation in native applications from a validated external calculation result, followed by detailed native read-back, rollback/failure testing and save/close/reopen acceptance. Current BIMCraft work is still a constrained proposal/detail/read-back foundation, not full rebar creation acceptance.
7. Continue real four-host GUI acceptance. CI compilation, MCP stdio smoke and Python syntax tests are not native CAD/BIM drawing acceptance.

Current PR #25 remains open and draft. This addendum records code/CI progress only; it does not authorize Kaggle submission, change the active 6k budget, claim a candidate dataset PASS, or claim installed-host acceptance.

## 2026-12-31 — Next3D-owned engineering rules and slab classification

This work continues on PR #25 / `nextai-phase3-action-planning-20261228`. It does not change the Phase 3 6,000-step training guard, the separate 30,000-candidate path, or submit any Kaggle kernel.

### Model-independent rule ownership

- Engineering playbooks remain embedded in the NextAI MCP application and are exposed to any connected reasoning client; they do not require Qwen weights.
- Added `nextai.classify_slab_panel_behaviour` to the MCP surface. It is an application-owned read-only rule tool. Its v1 scope is regular rectangular panels with no openings.
- The classifier requires measured X/Y clear spans, all four physical edge conditions, supporting member IDs for supported edges, explicit source drawing provenance, selected project code/edition/National Annex or local adoption, and a source-hashed classification-method record.
- It distinguishes supported one-way, two-way and cantilever cases and returns the moment regions, reinforcement face/direction groups and checks expected from the external calculation model. It calculates no moments, steel area or reinforcement sizes.
- Unknown supports and unsupported topologies are blocked. Panels with openings and irregular geometry are blocked until local opening/plate-effect methods are implemented. The four-edge case requires an explicit project-selected ratio method; no universal threshold is silently assumed.
- Candidate validation no longer accepts slab geometry from the external model as its source of truth. Slab panels must be present in the original Next3D design brief. The validator finds the panel by ID, reclassifies it, then checks that returned moment components match the Next3D classification. Extra, inapplicable moment components are rejected.
- The classification result reports that its method source hash/review metadata are present but are not yet resolved against a trusted authoritative code-method registry. This is an explicit remaining limitation—not a claim of verified code interpretation.

### Architectural shared-wall rule

- The floor-plan validator now keys an opening interval to the physical wall and global interval, not only to a room-side label.
- A door and window that two adjacent rooms describe on opposite faces of the same wall cannot overlap the same physical opening.
- A regression test was added for a Living Room east wall and Kitchen west wall collision.

### Test and documentation changes

- The native connector workflow now includes the shared-wall regression and the MCP classifier smoke checks for one-way, two-way and cantilever panels.
- Structural candidate CI fixtures now put the panel geometry/source/method record in the original project brief, not inside the external calculation result.
- Updated the structural curriculum, MCP README and model-independent playbook test.

### Outstanding / do not overclaim

- The current classification-method metadata is checked for completeness and hash format, but a trusted, versioned code-method registry that resolves source hashes to licensed authoritative clauses is still outstanding.
- The full applicable BS/EN Eurocode/National Annex/Nigerian authority texts and discipline-specific standards are not all encoded in Next3D. Existing code profiles are a selection/provenance framework, not complete normative-code coverage.
- No independent slab/beam/column/foundation solver has been implemented. External calculation responses remain draft, and an independent registered engineer must review them.
- Reinforcement verification still needs code-backed checks for required/provided steel area, selected bar diameter (e.g. 12 or 16 mm), maximum/minimum spacing, clear spacing, cover, anchorage, lap, crack control, shear and congestion.
- Slab openings, irregular panels, discontinuous support patterns, flat slabs/punching, ribbed/waffle slabs, transfer conditions, composite/prestressed/timber/steel systems remain outside this v1 classifier and must fail closed or use separate validated methods.
- Native structural reinforcement creation/read-back and interactive acceptance in AutoCAD, Revit, FreeCAD and BIMCraft remain separate outstanding work.
- No GPU training, Kaggle submission, new candidate checkpoint or consumption of GPU quota occurred in this rule-engine work.

Latest implementation commits include:
- `1ab600f25a8017ac8b445c851ce0aafd5931708e` — shared physical-wall opening collision rule.
- `3e5620bc81dedbaafb2205749124e7d67610f1bb` — opposite-face door/window regression test.
- `ea578a125d910ba3a5735d558915bf1dce11bb37` — Next3D slab classification and candidate validation.
- `0fe45127614f47a01c50dc865773b2a9b9ba124e` — MCP slab classifier tool.
- `9d4e605e8b7e74cd668a1cf4a1d69d22bb011072` — workflow coverage and MCP smoke cases.
- `3bd2eb0511fd1e210bc6850e6d59c3e8d9208bf1` — structural curriculum.
- `db5ec2f1bd8e9ece5bd9c31870946be4bde62f2b` — MCP README.
- `d7c265e975d6c7136d5e444b81eb2904410d2553` — shared playbook test.
- `debbf10f38bdeda30a9c1a293ae4923efdd157b4` — bind slab geometry to source brief.
- `8e60399a7d5ea50799835ba53a5699cb1723b752` — reject non-applicable slab moment components.
- `ff6d24f7e7661641a154774ab590963d4238aaf3` — update structural CI brief/candidate fixture.

## 2026-12-31 — MCP structural floor-role parity and code registry consistency

- The C# MCP structural brief now requires `storeys_above_ground`, `storey_count = storeys_above_ground + 1`, explicit occupied native level IDs and strictly increasing measured elevations.
- Slab panels now declare one of three source-backed roles: `ground_bearing_slab`, `suspended_floor_slab` or `roof_slab`, each with its native `level_id`.
- A bungalow is limited to one occupied ground level and is explicitly blocked from containing an intermediate suspended floor slab. A ground-bearing slab and a roof slab/framed roof remain valid, separate building elements.
- Every occupied level above ground must contain at least one source-confirmed suspended slab assigned to that level. The MCP path now enforces this instead of leaving the rule only in the Python orchestration validator.
- Ground-bearing slabs are not classified as one-way/two-way suspended panels. Their calculations remain blocked in this MCP route pending a dedicated ground/subgrade support method. Roof slabs require an explicit project roof level.
- The structural workflow contract now returns the same complete installed code-profile registry as the engineering playbook; stale hard-coded profile aliases were removed.
- CI adds a valid Ground + First brief, direct ground-bearing classifier rejection, a bungalow-with-suspended-slab rejection and a multi-storey missing-upper-slab rejection.
- Duplicate reinforcement face/direction groups are now rejected by the candidate structure validator.
- This remains structural workflow validation, not a numerical solver, complete code text/clauses, reinforcement compliance certification or native rebar acceptance. No Kaggle submission or GPU training is performed by this work.

## 2026-12-31 — Separate roof-level semantics

- Native model levels may include additional source-backed roof, basement or structural reference levels beyond the occupied floor count.
- `occupied_floor_level_ids` alone determines the occupied floor count and remains ordered ground-up; additional reference levels do not create extra occupied storeys.
- A `roof_slab` must reference an explicit `project.roof_level_id` that exists in the native model, is not one of the occupied floor IDs, and has an elevation above the top occupied floor.
- Added an MCP acceptance fixture proving a bungalow can contain a source-backed roof slab on a separate roof level while still having zero upper occupied storeys and no intermediate suspended floor slab.

## 2026-12-31 — Structural member route registry

- Added the versioned Next3D-owned resource `training/nextai/operator_phase3/structural_member_design_routes.v1.json`, embedded in the MCP server and returned in the shared model-independent engineering playbook.
- Added read-only MCP tool `nextai.get_structural_member_design_route`. It returns a selected column, beam, solid-slab, flat-slab, waffle-slab or ribbed-slab workflow with required source facts, classifications, effects, code checks, reinforcement groups, diagrams and drawing outputs.
- Column requirements distinguish short/slender about each principal axis, braced/unbraced frame stability and axial-only/uniaxial/biaxial actions. The output contract requests N-M interaction evidence and moments over the column height.
- Beam requirements distinguish simply supported/continuous/frame-continuous/cantilever behaviour and request sagging span moments, hogging support moments, shear, torsion where applicable and serviceability diagrams.
- Flat-slab route explicitly requires column/middle strips and punching-shear checks. Waffle route explicitly requires topping, ribs in both directions, void formers and solid support zones.
- Load factors must come from source-reviewed combinations for the exact project-selected code edition. The rule registry never assumes `1.4Gk + 1.6Qk` or another default.
- This is a design workflow/output registry, not verified normative formulas, a clause database, numerical solver or reinforcement verifier. Its route completeness does not establish code compliance. Result validation, trusted clause/method packs and independent engineer review remain outstanding.

## 2026-12-31 — Source-backed load combinations and clause-linked PASS evidence

- The structural brief now requires at least one explicit load combination. Each combination must identify the exact selected code profile/title/edition, method clause, source reference and SHA-256, provenance status, and explicit factors mapped to known action cases.
- The calculation candidate must return exact factor receipts for every selected combination. Any changed, omitted, duplicated or unrequested factor blocks the candidate. The validator does not create load combinations or default to `1.4Gk + 1.6Qk`.
- A reported PASS now requires the selected code profile/title/edition, exact method clause reference, source reference/hash metadata, selected governing combination, demand, resistance-or-limit, utilization ratio, unit and evidence reference. Utilization must reconcile to demand divided by resistance/limit and remain at or below unity.
- This is evidence-shape and factor-consistency validation. Method source bytes are not yet resolved against a trusted normative clause registry, and the external solver's arithmetic is not independently reproduced. The candidate remains a draft pending qualified independent engineering review.

## 2026-12-31 — Source-bound column and beam candidate identity

- The structural brief now supports `project.structural_members` as the source-confirmed column/beam inventory. Column/beam scopes require their requested member classes in this inventory.
- Every inventory member must provide a unique member ID and native element ID, live native level, confirmed source status, drawing SHA-256/sheet/location and all member-specific input facts required by its column or beam pattern.
- Returned column/beam candidates are now rejected unless their member type, native element ID and level match the original project inventory and every required design input is semantically equal to the source-bound facts. This prevents the reasoning model from silently changing section dimensions, grid/span, supports/restraints, loads or continuity.
- Slab candidates are now bound to the source panel's native element ID and level as well as the source panel ID. The MCP smoke fixture has been corrected so its slab candidate points to the actual First Floor panel level.

## 2026-12-31 — Distinct source classifiers for concrete slab families

- Slab source panels must now identify their project-selected family: `solid`, `flat`, `waffle` or `ribbed`. A candidate must repeat the same family; changing the family in the response is blocked.
- Solid slab continues to use the one-way/two-way/cantilever support-edge classifier.
- Flat slab has a separate source rule requiring its selected analysis method, source-confirmed column support positions and explicit drop-panel inventory. Its required checks include column-strip/middle-strip flexure and punching shear.
- Waffle slab has a separate source rule requiring topping thickness, rib width/depth/spacing in both axes, void formers, column supports and solid support zones. It returns distinct x/y rib and topping moment requirements and checks.
- Ribbed slab has a separate source rule requiring primary rib direction, topping, rib geometry, void formers and support zones.
- These classifications still do not calculate the slab moments or reinforcement sizes. Normative formula/clause resolution and numerical result validation remain outstanding.

## 31 December — repair Windows structural fixture ordering

- The latest PR-head native connector run `52942920992` failed in its Windows PowerShell integration script before the structural MCP validation. The exact error was `A null key is not allowed in a hash literal` at the first flat-slab fixture assignment.
- Root cause: flat/waffle/ribbed test fixture assignments were placed after opening the `$structuralBrief` hashtable but before completing it. PowerShell interpreted those assignments as hashtable keys.
- Moved the three slab-system fixture constructions before the structural brief declaration. The brief still receives the four-panel list, while production code and validation strictness are unchanged.
- Awaiting rerun; this repair is not yet claimed green. No numerical solver, normative formula pack or interactive desktop acceptance is claimed.


## 31 December 2026 — expanded native column action-state decision matrix

- Expanded the Windows MCP integration smoke test for `nextai.classify_column_action_state` from two fixtures to five: concurrent biaxial actions, X/Y axes separated across combinations/stations, axial-only, uniaxial X and uniaxial Y.
- Each single-axis fixture supplies explicit numerical `NEd`, `MxEd` and `MyEd` values, including zeroes, and references the matching source-bound combination and exact project-selected code profile. The test checks the expected classification and verifies biaxial interaction is not requested for axial-only or uniaxial cases.
- This decision matrix still classifies action states only. It does not calculate axial/moment resistance, slenderness, effective length, bracing/sway stability or bar quantity. Those remain dependent on exact verified code-method packs and global-frame analysis evidence.
- Current method registry remains intentionally empty until normative source bytes, clause/equation/table references, applicability, variable ranges, independent numerical traces and approved engineer review are admitted. No synthetic example is labelled a real code calculation.


## 31 December 2026 — calculation method packs now require reproducible intermediate traces

- The method-pack schema now requires each independent verification example to include exactly one ordered trace row for every calculation step. Each row records the referenced equation, numerical inputs, numerical outputs, units, per-output comparison tolerances and the clause/reference basis for the tolerance.
- Admission validation now checks that each step's inputs and outputs match its referenced equation, output units match the variable catalogue, trace inputs reconcile to the example inputs or previous step outputs, and all numeric values remain inside the declared ranges.
- The hash-bound independent engine result must now reproduce every intermediate step and unit, not only the final answer. Final expected values are still compared with their explicit tolerance. Missing, reordered, wrong-equation, out-of-range or non-reproduced steps block admission.
- This is an auditability and evidence gate, not a formula engine and not a source of invented code equations. The production method registry still has zero verified normative packs; all synthetic cases in unit tests are explicitly test-only.


## 31 December 2026 — trace-admission assertion wording repair

- The first exact-head run of the new method-pack trace tests correctly rejected an independently supplied intermediate value that differed from the expected trace. The test itself expected a different word ordering in the diagnostic and therefore failed despite the validator rejecting the bad value.
- Updated the test assertion to match the emitted diagnostic. No validator condition, numeric tolerance or admission rule was weakened.


## 31 December 2026 — explicit native room-area annotations

- AutoCAD's native MText room label now includes the rectangular room-layout allocation area in m², and the operation returns an area map keyed by stable room ID. The returned basis is explicitly not native net room area.
- FreeCAD's native Draft text label now includes layout allocation area in m² and stores the numeric value and measurement-basis description as object properties. This is not represented as certified net room area.
- Revit continues to derive room area from bounded native Room.Area and now places an explicit view-specific TextNote containing that measured m² value for each room, independently of whether the loaded Room Tag family includes an Area field. The operation returns the annotation element IDs and identifies native bounded-room area as the basis.
- Updated source-contract checks cover all three native host implementations. Windows compile and adapter syntax workflows must pass before this is considered integrated; no GUI save-close-reopen acceptance is claimed.
- Also aligned the method-pack negative-test diagnostic assertion with the validator's actual stable phrase; no calculation admission rule was weakened.


## 31 December 2026 — Revit area-note fallback text correction

- Changed the no-Room-Tag fallback to a single-line `Room name — AREA: xx.xx m²` note. This avoids rendering a literal backslash sequence and keeps the room identifier visible when no Room Tag family is loaded.


## 31 December 2026 — BIMCraft beam stirrup station read-back contract repair

- The beam reinforcement compiler already reproduced BIMCraft's pinned station-generation algorithm and checked the BBS quantity and maximum pitch. Its proposal omitted the resulting exact `expected_station_positions_mm` array and the reviewed symmetric end-zone limits from `expected_readback_groups`.
- Added those fields to the stirrup read-back expectation. The native post-action gate can now compare actual `station_positions_mm` against an exact planned list, with the symmetric end-zone length and maximum pitch retained as evidence.
- Clarified the rejection message for a non-full-member zoned link group. The compiler still supports only the reviewed symmetric BIMCraft `stirrup.ends` pattern and still blocks arbitrary support/span zones; this does not imply arbitrary beam detailing is supported.

## 31 December 2026 — code-bound method library and column/beam action classification

- Added the Next3D-owned structural_calculation_method_library.v1.json registry and strict structural_calculation_method_pack.v1.schema.json. The registry has **zero verified normative packs** by design. The read-only nextai.get_structural_calculation_method_library tool returns no verified method for a selected code profile/edition until a complete pack is admitted.
- Added validate_structural_method_pack.py. Admission requires real source-document bytes and matching SHA-256 values, documented source-access/rights records, the exact selected code edition and jurisdiction, a project-authority reference and project-specific legacy-use justification where applicable, National Annex/local-adoption sources where required, exact clause/equation/table cross-links, input units and permitted ranges, source-bound load factors, ordered calculation steps, a complete intermediate trace, hash-bound independent engine/result/verification artifacts, reconciliation of intermediate and final values, reinforcement/drawing outputs and a hash-bound approved independent engineer review.
- A column pack must require cross-section geometry, positioned longitudinal bars, tie path, leg/cross-tie counts and tie-zone outputs. A pack cannot pass simply by giving an area of steel or a bar count. Synthetic unit-test data is explicitly test-only and is not a verified design example.
- Added nextai.classify_column_action_state. It identifies concurrent biaxial loading only when non-zero Mx and My coexist in the same source-bound combination/section/station. It distinguishes this from unrelated X/Y maxima, and the Windows MCP decision matrix passes five cases: concurrent biaxial, X/Y at separate states, axial-only, uniaxial X and uniaxial Y. It always represents one physical column and one cage. This is action classification, not a code resistance/steel calculation; short/slender and braced/unbraced stability calculations remain dependent on verified methods and global-frame evidence.
- Added nextai.classify_beam_action_envelope. It keeps continuous spans tied by their shared physical support IDs and classifies positive sagging/bottom-tension and negative hogging/top-tension actions, while retaining shear, torsion, axial and deflection responses by combination/span/section/station. The Windows MCP two-span continuous-beam smoke passed. It does not calculate flexural/shear/torsional resistance, deflection acceptance or bar quantities.
- The structural calculation result validator now requires actual column cage coordinates and a closed cover-bounded tie path. It rejects missing bar positions, incorrect bar count, physically overlapping/out-of-core bars, bars outside the tie path, invalid tie path closure and tie zones that do not have positive length. Normative minimum clear spacing, steel ratio, confinement and code-specific tie spacing are not invented by this geometry validator.
- The room-area workflow now emits room-by-room m² labels and an explicit area basis. Rectangular room allocation area is identified as a layout estimate; native net room area remains pending until host geometry is created and read back. It must not be represented as final net measured area.
- Expanded planning CI on the tested head ran and passed: structural orchestration 19 tests; structural calculation result 26; BIMCraft reinforcement layout 12; method library 26; shared engineering playbook 14; area-aware room layout 7; and architectural/floor-plan intake 29. The BIMCraft suite includes the pinned symmetric end-zone acceptance, mismatch rejection and full-span tighter-spacing cases.
- Windows native connector run 52955101648 passed on this tested head. Logs show zero compiler errors and MCP PASS receipts for all five column action classes and the continuous-beam sagging/hogging/shear/torsion smoke. These are Windows compilation/MCP tests, not interactive AutoCAD/Revit/FreeCAD/BIMCraft create-edit-save-close-reopen acceptance.
- Planning-supervision run 52955101678 passed on the tested head. Kaggle preflight run 52955101706 failed closed with PINNED_PHASE3_SOURCE_FILE_CHANGED: training/nextai/operator_phase3/NEXTAI_STRUCTURAL_PLANNING_CURRICULUM.v1.json against immutable source commit 28fb6ac5947595b6550f32bd231881ac121b6eb5. Do not weaken or rewrite this source pin to conceal the mismatch. No Kaggle notebook was submitted and no GPU quota was used.
- BIMCraft end-zone support is limited to the exact pinned source revision e589172ce701d087185d8e83b665591dda675a1f and its symmetric stirrup.ends setting (same closer length and pitch at each end, with a middle run). The compiler reproduces that revision's station and rebar-detail grouping rules and checks total BBS quantity against predicted station count. Its post-action contract checks the actual fields BIMCraft exposes: grouped mark/layer/diameter/count/spacing/length/native bar IDs and default detail-section stations. **BIMCraft rebar_detail does not expose every bar's longitudinal coordinate**; an additional per-ID geometry query remains outstanding. Arbitrary internal support/span zones are still blocked. The compiler creates a non-authorizing proposal; it has not executed a live BIMCraft document.
- Correction to the older BIMCraft beam stirrup station read-back note above: do not expect a native station_positions_mm readback field. Exact predicted coordinates are retained as a plan-side calculation, while native acceptance uses the actual rebar-detail set fields and section stations described above.

### Remaining blockers before code-based structural design

1. No verified normative BS 8110 or Eurocode method pack is installed yet. Consequently the system must not report code-verified column/beam/slab design values or final reinforcement quantities from the empty library.
2. The first real pack requires an authorized source copy for the chosen code edition and any applicable National Annex/local adoption, with exact clause/equation/table references and independent worked-example evidence. BS 8110 remains a legacy/project-authority-selected basis; it is never mixed with Eurocode factors.
3. Column short/slender and braced/unbraced calculations, N–Mx–My interaction/resistance, beam flexure/shear/torsion/deflection calculations, and the separate solid/flat/waffle/ribbed slab numerical methods still need those source-reviewed equation packs and independent test vectors.
4. Live native host execution, drawing geometry readback, user authorization, and save-close-reopen acceptance remain separate gates. Passing CI or producing a proposal does not satisfy them.


## 31 December 2026 — repair immutable Phase 3 notebook source pin

- Updated `training/nextai/kaggle-operator-phase3-6000/nextai_phase3_native_operator_6000.ipynb` so `SOURCE_COMMIT` pins `7cc9d1f932bb80af94e342a9309a17459ae78ff3` instead of the stale `14bab8fcfe775535fdb7735ccf10757134e21564`.
- Before changing the pin, compared the Git tree/blob IDs for every one of the 21 source files the Kaggle preflight checks. The chosen immutable snapshot contains all 21 files byte-for-byte identical to the current PR branch at the time of verification; no integrity check or source-file comparison was weakened.
- Updated `tests/nextai/test_nextai_phase3_notebook_syntax.py` to assert the new exact source SHA. The test still requires the notebook's immutable commit pin and checks the exact value.
- Exact-head planning-supervision workflow [52958109479](https://github.com/28royalpapi/Next3D/actions/runs/52958109479): **PASS** on `bbaa801798ca3b281b6b7c9c00f5bf9091d5f097`.
- Exact-head native connector workflow [52958109533](https://github.com/28royalpapi/Next3D/actions/runs/52958109533): **PASS**. Python handoff/FreeCAD checks passed; Windows standalone NextAI desktop, MCP server and stdio discovery passed; AutoCAD 2027 and Revit 2021–2027 compilation completed successfully. This remains build/contract evidence, not installed-application create/edit/undo/save/close/reopen acceptance.
- Exact-head Kaggle preflight [52958109448](https://github.com/28royalpapi/Next3D/actions/runs/52958109448): workflow **PASS**. Source pin, notebook syntax and Phase 2 adapter provenance passed; Kaggle authentication passed for the configured account. The emitted decision receipt is correctly **BLOCKED** with `training_submission_allowed=false` because `habeeblateef/nextai-phase3-planning-supervision-6000` is not found in the authenticated private dataset list and cannot be verified/downloaded. No Phase 3 GPU submission or training occurred.
- Current PR #25 branch/head at this checkpoint: `nextai-phase3-action-planning-20261228` / `bbaa801798ca3b281b6b7c9c00f5bf9091d5f097`.

### Structural engineering status remains unchanged

- The source-backed column/beam/slab routes, action-state classifiers, reinforcement/result schemas, code-profile registry and method-pack admission validator are present.
- The verified normative method registry still has **zero** admitted BS 8110 or Eurocode packs. No code-verified reinforcement quantity or code-compliance pass may be claimed until an authorized exact-edition source pack, independently reproduced numerical traces, and qualified independent engineer review are admitted.
- Column short/slender and braced/unbraced analysis, axial/uniaxial/biaxial resistance and longitudinal/link sizing remain formula/solver blockers. The current tests prove classification and geometry contracts only.
- Beam sagging/hogging action classification exists; beam flexural/shear/torsion/deflection calculations and complete top/bottom/link zoning remain formula/solver blockers.
- Solid, flat, waffle and ribbed slab family classifiers exist; normative moment/punching/shear calculations and reinforcement sizing remain blockers.
- Reinforcement result detail includes bar groups, cover, anchorage/laps, section details, bar schedules and column cage geometry. BIMCraft's current beam compiler remains a narrow proposal-only subset; no general four-host native reinforcement acceptance is established.
- The architectural principles document already encodes a single external perimeter, shared internal partitions, true wall-hosted openings, room adjacency/area handling and interactive edit requirements. The user's requested default that habitable rooms receive windows, with smaller/privacy-conscious bathroom windows where appropriate, should be captured explicitly as a Next3D house-style rule and then enforced/tested separately; it must not override local ventilation/daylight, fire or planning requirements.
- Phase 3 planning dataset remains unpublished/not discoverable as a private Kaggle input. Preserve the exact 6,000 additional-step guard and Phase 2 lineage; do not submit a run until the complete reviewed 2,400/298/298 dataset and independent preflight receipt pass.
- Four-host interactive native acceptance remains separate and outstanding. No host GUI receipts are inferred from CI compilation.


## 31 December 2026 — structural rule enforcement and reinforcement selection expansion

Current source checkpoint: PR #25 branch `nextai-phase3-action-planning-20261228`, head `f94482787aa01d3b9405f13052a241f6e80ab138`.

### Structural calculation/result enforcement

- Extended the structural result schema with typed check categories and explicit `applicability`. An applicable check must pass, reconcile its utilisation ratio to demand/capacity and remain within unity. A not-applicable check must be `not_evaluated` and include a reason. Core checks cannot be waived as N/A.
- Required column coverage now includes axial resistance, bending interaction, X/Y slenderness, minimum eccentricity, shear resistance, longitudinal steel, transverse reinforcement, transverse bar diameter, tie-spacing/confinement, clear spacing and cover/anchorage/laps. Second-order and torsion-style checks remain conditionally applicable only with explicit evidence.
- Beam coverage includes flexure, shear, deflection, crack control, longitudinal reinforcement, link diameter and link spacing; torsion is conditional and needs a supported reason if N/A.
- Bound each slab member to `solid`, `flat`, `waffle` or `ribbed`, plus `confirmed_from_source` or `user_selected` provenance. The result must repeat the same slab family. Flat slabs require column-integrity/punching evidence; waffle slabs require topping, both rib directions, rib shear and rib/topping interface checks; ribbed slabs require topping and primary-rib checks.
- Published these exact result-check categories and required reinforcement outputs in `structural_member_design_routes.v1.json`; strengthened member classification evidence so bracing is not guessed from plan appearance and slab families are not inferred from an architectural ceiling plan alone.
- Column method-pack schema now requires source-linked effective-length factor tables and short-column slenderness limits for both principal axes. The validator checks that those rows resolve to exact admitted method references.
- Added read-only MCP tool `nextai.classify_column_stability`. It preserves engineer-reviewed braced/unbraced evidence independently for X/Y. Short/slender classification is withheld until an exact-edition verified column method pack is present. It does not calculate resistance or reinforcement.

### Deterministic reinforcement selection helpers

- Added `structural_reinforcement_selector.py` with proposal-only selectors for:
  - distributed reinforcement (selected diameter recalculates c/c spacing and bar count);
  - rectangular column perimeter cages (12/16 mm selection recalculates longitudinal bar count and coordinates);
  - beam longitudinal top/bottom bar groups (sagging span = bottom; hogging/cantilever support = top; selected diameter recalculates count, provided area, spacing and section coordinates);
  - beam shear links and column ties (selected diameter recalculates spacing and station quantity; returns closed-link path, zone, leg and cross-tie counts).
- All detailing limits are read from an immutable, hash-verified, independently approved, Next3D-registered method pack with each applied limit bound to an exact source and method reference. Selector proposals do not authorise native mutation.
- Added regression tests for 12/16 mm changes, family mismatches, top/bottom semantics, single-layer congestion, spacing/diameter limits, column cage fit, link/tie station quantities and method-registry binding.
- These helpers receive required steel area or required transverse steel density from a separate calculation result. They do **not** calculate design moments, shear, torsion, deflection or required steel demand.

### Residential architectural window enforcement

- The shared floor-plan contract now audits room-by-room exterior-window coverage for residential and mixed-use layouts. Internal glazing does not count as an exterior window. Bathrooms/ensuites require an explicit privacy treatment: high sill, obscure glazing, both, or an external privacy screen.
- Window dimensions are not hard-coded for bathrooms. The design policy asks for user selection or an exact verified local design requirement; it is not represented as building-code certification.
- Approved no-window exceptions require explicit user approval, a reason and a ventilation/daylight basis reference, and must resolve to one room. The global `window_exceptions` register is preserved in the normalized floor-plan payload.
- The Windows designer's pre-native `ValidateOpeningSchedule` gate now checks each room's actual perimeter sides and blocks modelling if an enclosed residential/mixed-use room lacks an exterior opening without an approved room-specific exception. Bathroom/ensuite windows without a privacy strategy are blocked.
- Multi-storey exceptions require stable room IDs, preventing a room-name exception from silently applying to another floor. The guided/custom prompt no longer treats a total window count of zero as sufficient to override the per-room rule.
- Tests cover missing room windows, internal glazing, bathroom privacy, exceptions, ambiguous room names, mixed-use plans and Windows designer source contracts.

### CI and Kaggle evidence at this checkpoint

- Planning-supervision workflow [52966815883](https://github.com/28royalpapi/Next3D/actions/runs/52966815883): **PASS** on `f94482787aa01d3b9405f13052a241f6e80ab138`. It includes the structural method/result checks, reinforcement selector regression suite and floor-plan contract tests.
- Windows/native connector workflow [52966607299](https://github.com/28royalpapi/Next3D/actions/runs/52966607299): **PASS** on `92a63ceb6d37f60580fce1281d302d35771f4a63`. Standalone NextAI desktop, MCP server and stdio tool discovery built/passed; AutoCAD 2027 and Revit 2021–2027 adapters compiled. The four relevant Windows/MCP source files (designer control, structural MCP contract, Program tool registration and native workflow) have identical Git blob hashes on the current `f944827` head, so this build evidence covers those unchanged C# files at the current checkpoint.
- Kaggle preflight [52966607233](https://github.com/28royalpapi/Next3D/actions/runs/52966607233): workflow **PASS**; immutable source pin `6f67337b99a7b3f02f805f536dc121812f1ae3da`, Phase 2 lineage, notebook and Kaggle authentication checks pass. Its emitted decision remains **BLOCKED** with `training_submission_allowed=false` because `habeeblateef/nextai-phase3-planning-supervision-6000` is not visible in the authenticated private dataset list and cannot be downloaded/verified. No Kaggle training was submitted and no GPU quota was used.

### Remaining engineering blockers — do not overclaim

1. The verified normative method registry still contains **zero** admitted BS 8110 or Eurocode packs. No code-verified required steel area, final bar count, compliant link spacing or structural pass may be claimed until authorised exact-edition source copies, clause-linked method packs, independent numerical traces and qualified engineer approval are admitted.
2. Short/slender classification still cannot return a code label until the relevant exact-edition column pack is admitted; the MCP operation correctly returns `requires_verified_method_pack` with the current empty registry.
3. The deterministic reinforcement selectors are proposal helpers and test-covered, but they are not yet an end-to-end user-facing diameter selector wired through the full desktop/MCP approval/execution/receipt flow.
4. Native reinforcement creation/read-back, per-host drawings/BBS, and interactive AutoCAD/Revit/FreeCAD/BIMCraft save-close-reopen acceptance remain outstanding. CI compilation is not desktop acceptance.
5. Four-host acceptance and the complete reviewed Phase 3 planning corpus remain separate release gates. The private Phase 3 dataset is still missing; preserve the 6,000-additional-step guard and Phase 2 adapter lineage. Do not submit training until independent preflight explicitly permits it.


## 31 December 2026 — synthetic structural method packs cannot claim verification

- Closed a method-admission status ambiguity in \`training/nextai/operator_phase3/validate_structural_method_pack.py\`: the validator previously returned \`VERIFIED_METHOD_PACK\` for the repository's explicitly synthetic \`TEST ONLY\` fixture after it passed structural/provenance consistency checks.
- The validator now detects test-only markers in \`limit_states\`, \`method_title\`, source publisher and rights-record metadata. Such fixtures return \`TEST_ONLY_VALIDATION\` and \`admission_eligible=false\`; genuine candidate packs retain \`VERIFIED_METHOD_PACK\` only after all existing source-byte, hash, trace, independent-engine, result and engineer-review checks.
- Updated \`tests/nextai/test_structural_calculation_method_library.py\` to assert that the synthetic fixture is test-only and admission-ineligible. No formula, code factor, test tolerance or engineering acceptance criterion was weakened.
- Commits: validator \`8e04e286fe6fd630c5e50cc8bef649bb2cd8feca\`; regression test \`973819ac68228e8e747ea313e3040f97c6b001cd\`.
- Exact-head planning-supervision workflow [52967496566](https://github.com/28royalpapi/Next3D/actions/runs/52967496566) and native connector workflow [52967496574](https://github.com/28royalpapi/Next3D/actions/runs/52967496574) were still running when this note was written. Their final results must be checked before calling the change green.
- Kaggle preflight [52967496581](https://github.com/28royalpapi/Next3D/actions/runs/52967496581) is a no-training gate only. No training submission is authorised by this code change.
- This closes a test-fixture/receipt ambiguity only. The verified normative method registry still contains zero admitted BS 8110 or Eurocode packs. No structural design values are now enabled by this change.


## 31 December 2026 — structural/architectural enforcement and floor-plan edit receipt hardening

Checkpoint before this handoff-only commit: `140bc210f5cd734ac983f7b2b06c9e021de2d70d`.

### Implemented in this session

- AutoCAD floor-plan native area readback declarations were moved to the enclosing Build scope so the returned receipt can expose the native room-area measurements created inside the transaction. The measurement remains distinct from the allocated rectangle area.
- The area-aware solver now preserves a full-floor-plate room at the measured envelope dimensions when its target area exactly equals the gross floor-plate area; it does not resize over-allocated rooms. Exterior opening destination parsing now treats explicit JSON null as no destination rather than the string `"None"`.
- Corrected the existing-user-window regression fixture from 100 m² to 80 m² on a 10,000 × 8,000 mm floor plate. The separate over-allocation test remains unchanged and must continue to reject impossible room programmes.
- The Kaggle Phase 3 notebook immutable source pin and its exact test expectation were advanced to source snapshot commit `9383cd3ab51373d6643e056cdd9a40aba6fbf68a`, which contains the updated validator and host-source files. The preflight still compares the pinned files; no integrity check was weakened.
- The two-way slab result validator already requires X-positive, X-negative, Y-positive and Y-negative components. It binds each component to its governing source load combination, a passed direction-matched flexural check, span/support region, bottom/top tension face and matching reinforcement bar marks. Its existing tests cover missing components and incorrect face/direction mapping.
- Column result validation already binds column mark, plan/section/bracing sheet references, grid, storey elevations, section geometry, bracing evidence, X/Y slenderness results, action state, axial and interaction checks, provided steel area and tie geometry. Beam validation already binds support IDs, measured support-face stations, clear spans, source references, support-zone extents, bar faces and shear-link zones.
- Strengthened `floorplan_edit_contract.py`: an approval permit now carries both the before-plan and approved after-plan hashes; a native receipt must reproduce both exact hashes as well as the base document revision and a new post-commit revision. Added regression coverage for mismatched before/after hashes and all-or-nothing preview behaviour when a later operation in a batch fails.
- Commits in this work sequence: `9383cd3ab51373d6643e056cdd9a40aba6fbf68a`, `84230961152c0ac925766406ae6d088a850679da`, `4fd93963b619e4452055c408fa83edbc249bfb99`, `c10361455fffe59ee696d012b69338420dd958e8`, `524d77cd0552428a5751e011d033dcb8cd4515f5`, and `140bc210f5cd734ac983f7b2b06c9e021de2d70d`.

### Verification at checkpoint

- Planning-supervision run `52986450191` exposed only the existing-window test fixture's impossible 100 m² target on an 80 m² plate. The test was corrected to 80 m² without changing the solver's over-allocation guard. That run is not a passing verification.
- On the preceding planning run `52986197522`, the structural calculation result suite passed 48 tests, the structural orchestration suite passed 24, and the structural method-pack suite passed 28. The area-aware solver suite exposed the over-allocated existing-window fixture described above.
- Kaggle preflight on checkpoint `140bc210f5cd734ac983f7b2b06c9e021de2d70d`: `52986644543`, **PASS**. This is preflight only; no Kaggle training submission occurred.
- Live UI capture contract: `52986644466`, **PASS**.
- BIMpedia Clinic source audit: `52986644544`, **PASS**.
- buildingSMART Duplex four-model source audit: `52986644490`, **PASS**.
- Planning-supervision: `52986644485`, running at handoff time.
- Native connector: `52986644514`, running at handoff time; FreeCAD/typed handoff job passed, Windows AutoCAD/Revit compilation was still running.
- Other source-review workflows were still running/queued. Recheck all exact-head Actions after this handoff-only commit; do not carry forward these statuses as proof for the new head.

### Still outstanding — do not overclaim

1. The verified normative structural method registry still has zero admitted BS 8110 or Eurocode packs. Column and beam source/result validators are not numerical code solvers. Short/slender, braced/unbraced resistance, biaxial interaction, beam flexure/shear/torsion/deflection and slab numerical moments/reinforcement sizing remain blocked until authorized exact-edition sources, clause-linked methods, independently reproduced traces and qualified review are admitted.
2. The two-way slab four-component moment/face validation is implemented, but numerical moments and bar quantities are not independently calculated by Next3D.
3. AutoCAD, Revit and FreeCAD now expose native-derived room area paths in their builders; allocated rectangle area must remain separate. BIMCraft native net room-area readback remains unverified and must be implemented against its live query schema rather than guessed.
4. The floor-plan edit preview/approval/receipt contract is host-neutral and now hash-bound. It is not yet connected end-to-end to native room/wall/opening edit transactions in AutoCAD, Revit, FreeCAD and BIMCraft. Do not claim interactive native edit acceptance.
5. No four-host GUI create/edit/undo/save/close/reopen acceptance receipts were produced in this session.
6. No Phase 3 training submission occurred. Keep the exact 6,000-step planning guard and Phase 2 lineage. The Kaggle dataset availability and submission gate must be rechecked independently.

Next task: inspect the exact-head planning and native connector results after the current test-fixture correction, then implement the first host-specific transactional floor-plan edit adapter against exact live host schemas, without inventing action IDs or bypassing approval/receipt gates.


## 31 December 2026 — floor-plan regression correction and exact-head closeout

Current implementation checkpoint before this handoff update: `9b0d517e44420a44b97b84d4b0cdef7dff8240c8`.

### Correction to the preceding fixture notes

- The earlier `7abbe2e` test-only correction did **not** finish aligning both test inputs. Exact-head planning run [52986869188](https://github.com/28royalpapi/Next3D/actions/runs/52986869188) failed because the null-destination case had an 80 m² room on a 100 m² plate, while the existing-user-window case still requested 100 m² on an 80 m² plate.
- Corrected both fixtures in commit `9b0d517e44420a44b97b84d4b0cdef7dff8240c8`:
  - Null destination: 100 m² room on a 10,000 × 10,000 mm (100 m²) floor plate.
  - Existing user window: 80 m² room on a 10,000 × 8,000 mm (80 m²) floor plate.
- No solver behaviour, area limit, geometric constraint, or over-allocation guard was changed in this correction. The two inputs now exercise the intended full-floor-plate case.

### Exact-head verification on `9b0d517`

- Planning-supervision and trainer-curriculum workflow [52990374404](https://github.com/28royalpapi/Next3D/actions/runs/52990374404): **PASS**. The two corrected floor-plan tests pass. The workflow log shows 362 test executions across the planning, structural, architecture, reinforcement, notebook and trainer contract suites, plus the successful compile and image-hash audit steps.
- Native connector workflow [52990374458](https://github.com/28royalpapi/Next3D/actions/runs/52990374458): **PASS**, both jobs. Windows standalone NextAI desktop/shared gateway, MCP server and stdio tool discovery built/passed; AutoCAD 2027 and Revit 2021–2027 adapters compiled. Typed host handoff, FreeCAD/Python adapter tests, Phase 2 lineage and Python connector compilation passed.
- Kaggle preflight [52990374378](https://github.com/28royalpapi/Next3D/actions/runs/52990374378): workflow **PASS**, but the actual receipt is **BLOCKED**. Kaggle authentication passed; `habeeblateef/nextai-phase3-planning-supervision-6000` was not found in the authenticated `myPrivate` dataset list. The Phase 3 dataset was not downloaded and no manifests were inspected. `training_submission_allowed=false`, `training_kernel_push_attempted=false`, and `gpu_training_started=false`. The unchanged target is 6,000 additional steps, 22,000 cumulative, with 2,400/298/298 splits.
- Live UI capture contract [52990374505](https://github.com/28royalpapi/Next3D/actions/runs/52990374505): **PASS** (contract/workflow evidence only; not a four-host GUI acceptance receipt).
- BIMpedia Clinic source audit [52990374367](https://github.com/28royalpapi/Next3D/actions/runs/52990374367): **PASS**.
- buildingSMART Duplex four-model source audit [52990374397](https://github.com/28royalpapi/Next3D/actions/runs/52990374397): **PASS**.
- VTT BIM4LCA source archive index [52990374414](https://github.com/28royalpapi/Next3D/actions/runs/52990374414): **PASS**.
- Pinned IFC audit [52990374373], buildingSMART Duplex review views [52990374447], WBDG MEP audit/views [52990374472] and West Riverside review views [52990374523] were still running at closeout; recheck their final outcomes before relying on them.

### Remaining evidence boundaries

- Successful builds and automated contracts do not establish installed AutoCAD/Revit/FreeCAD/BIMCraft GUI execution, interactive selection/editing, actual rebar acceptance, or save/close/reopen persistence.
- The structural normative method registry still contains zero admitted verified BS 8110 or Eurocode method packs. Structural validators/classifiers/selectors do not constitute numerical code design.
- The host-neutral floor-plan edit permit/receipt contract is hash-bound, but no end-to-end native transactional room/wall/opening edit implementation has been accepted in all four hosts.
- Neither the 6k planning corpus nor the separate 30k candidate source/SFT corpus is published and validated for training. The 30k CPU preflight and GPU notebook are separate code paths, not evidence of a prepared dataset or training run.
- No Phase 3 Kaggle kernel push, GPU training or new adapter checkpoint occurred.

Next work: extend host-native transactional editing and native acceptance, continue structural method/source admission and drawing integration, and resolve Phase 3 dataset publication without weakening the existing 6k guard or the separate 30k checkpoint rules.


## 31 December 2026 — AutoCAD floor-plan editing wired through MCP and Windows approval

Implementation checkpoint before this handoff-only update: `16c42bb84f2537ead30ed061dff3713ed25b4e3d`.

### Native AutoCAD edit path implemented

- Added live native tool `autocad.apply_floor_plan_edit` in `adapters/autocad/NextAI.AutoCAD/AutoCADNativeToolDispatcher.cs` and a receipt-bound replacement mode in `FloorPlanBuilder.Build`.
- Added MCP proposal tool `nextai.propose_floor_plan_edit` in `apps/NextAI.McpServer/Program.cs`. It takes a prior verified AutoCAD floor-plan receipt ID, a proposed replacement plan and a review summary. It verifies receipt identity, exact AutoCAD document/version/session, source plan hash, single-storey scope, live edit-tool schema/hash and native ModelSpace revision. It queues a local approval request; it does not mutate the DWG.
- The unapproved permit explicitly carries `explicit_user_approval=false` and `native_apply_permitted=false`. The Windows `McpApprovalBridge` validates the source receipt, before/after hashes and compressed replacement data, displays a purpose-built approval summary, and changes the approval flags/recomputes the permit hash only after the user selects Yes. The exact live schema is revalidated before queuing the native action.
- The approved replacement plan is raw-DEFLATE compressed and Base64 encoded to respect the existing 64 KB native action argument limit. The compressed value is limited to 58 KB and the native decompressor enforces a 4 MB output cap. The source/before plan is checked against the selected immutable native receipt rather than duplicated in the permit.
- AutoCAD binds the action to the exact prior native object handles. Inside one DWG database transaction it checks the complete prior object set, erases only those ModelSpace entities, creates the replacement floor plan, reads back all new entities and computes the resulting ModelSpace revision hash before commit. A failure before commit aborts the transaction. The receipt returns new/replaced object IDs, plan hashes and before/after revisions.
- Guarded undo verifies that the ModelSpace revision has not changed since the edit, removes the new entities, restores the erased source entities and checks that the exact pre-edit ModelSpace revision is restored. Undo intentionally refuses after a later user edit rather than overwriting it.
- The Windows approval summary now identifies the source receipt, preview ID, floor-plate dimensions, resulting room/opening counts, and a bounded room-by-room change list: added, removed, renamed, function-changed, moved/resized and target-area-changed rooms. It shows at most 12 room change lines and reports any remaining count. Opening changes are represented by before/after opening counts; there is not yet a graphical before/after viewport preview.
- The first implementation is **AutoCAD-only and single-storey**. It does not yet wire equivalent transactions in Revit, FreeCAD or BIMCraft.

### Regression coverage

- Extended `tests/universal-host/test_floorplan_edit_contract.py` for canonical before/after plan bytes, compressed replacement round-trip, compressed-size ceiling, permit hash and atomic preview semantics.
- Extended `tests/universal-host/test_host_floorplan_source_contract.py` to assert the AutoCAD edit tool, exact receipt/schema/session/revision bindings, same-transaction object readback, guarded undo, the MCP proposal route and local approval ordering, plus room-level change summary coverage.
- Updated `.github/workflows/nextai-native-connector-contract.yml` MCP stdio smoke inventory to include the 34th tool, `nextai.propose_floor_plan_edit`. The preceding run had discovered 34 tools but the old smoke assertion still expected 33; the workflow expectation is now corrected.

### Exact-head CI on implementation head `16c42bb`

- Native connector workflow [53018590074](https://github.com/28royalpapi/Next3D/actions/runs/53018590074): **PASS**, both jobs. Windows standalone NextAI desktop/shared gateway, MCP server, 34-tool stdio discovery, AutoCAD 2027 compilation and Revit 2021–2027 compilation all passed. The typed host action handoff, FreeCAD/Python contract suite and Python compilation also passed.
- Planning-supervision and trainer curriculum [53018590112](https://github.com/28royalpapi/Next3D/actions/runs/53018590112): **PASS**.
- Kaggle no-submit preflight [53018590053](https://github.com/28royalpapi/Next3D/actions/runs/53018590053): workflow **PASS**, but the actual decision remains **BLOCKED**. The private Phase 3 planning dataset was not found in the authenticated `myPrivate` list and was not downloaded/verified. Receipt: `training_submission_allowed=false`, `training_kernel_push_attempted=false`, `gpu_training_started=false`. Required target remains 6,000 additional steps, 22,000 cumulative and 2,400/298/298 splits.

### Explicit remaining gaps — do not overclaim

1. **No installed AutoCAD desktop acceptance yet.** The implementation compiles and its source/contract tests pass, but this tool has not yet been run against a real open DWG in an installed AutoCAD GUI. No real native edit, undo, save, close, reopen or persistence receipt has been captured.
2. The approval screen has a textual room-change schedule, not a true graphical before/after drawing or viewport comparison. Opening details are counted but not yet itemized in that summary.
3. The first native edit transaction supports only a single-storey AutoCAD floor plan. It does not yet cover arbitrary user-created AutoCAD entities, multi-storey replacement, or transactional room/wall/opening edits in Revit, FreeCAD and BIMCraft.
4. The source receipt/ModelSpace hash and guarded undo are application code/CI evidence, not proof of actual installed-host rollback or persistence.
5. Structural normative method registry remains at zero admitted verified BS 8110 / Eurocode packs. No numerical code-compliant column/beam/slab design or native rebar acceptance is established.
6. Coordinated whole-building 3D MEP and full four-host staircase acceptance remain outstanding.
7. The 6k Phase 3 dataset and separate 30k source/SFT corpora are not ready/published for training. No Kaggle submission, GPU run or new training checkpoint occurred.

Next priority: exercise this AutoCAD approval/edit/undo path in an installed AutoCAD session with a controlled receipt-bound drawing, then capture native entity/revision receipts and save-close-reopen evidence before extending the same transaction pattern to another host.


## 31 December 2026 — multi-storey MEP native-route and coordination work

Implementation checkpoint: `ce6a630e20b02f4c63ed2034bd8306654e160810` on `nextai-phase3-action-planning-20261228`.

### Implemented in the MEP route/coordination sequence

- Added `mep_native_route_bridge.py` to compile validated building-level risers into exact active-host actions. It binds every route to a live host/version/document, current tool schema hash, coordinate registration and explicitly selected route type/size. It does not invent host element IDs or connectors.
- **Revit native routes:** the bridge targets the existing `revit.create_mep_route` path for native Pipe, Duct, Conduit and CableTray segments. Pipe/duct routes require exact active-project system and curve types, mapped Revit Levels, and both endpoint physical connectors from the live connector catalogue. The native route implementation verifies persisted element dimensions/length and connector readback; its receipt does not claim a complete network.
- **Revit shaft/slab gate:** route compilation requires a same-document, same-version, complete Opening/Floor inventory, a specific native shaft Opening with a full profile boundary, and a hosted penetration for each crossed Floor. Linked models currently block compilation until their geometry is coordinated.
- **Revit clash scan:** added a read-only native solid-intersection scan using the route profile envelope and exact endpoint-owner exclusions. A route is blocked if the scan is obstructed, truncated, stale, from another document, or does not match the exact route geometry/profile. The compiler requires a clear scan before producing an approval-gated route action.
- **Branches/fittings:** added explicit route-node incidence checks and fitting-degree/service/system consistency. Revit tee compilation requires three exact, distinct, free physical connectors belonging to verified route-creation receipts; native tee creation checks reciprocal connector references and rolls back/removes an unverified fitting.
- **Post-create network audit:** added a fresh Revit connector-catalogue readback builder bound to verified route/fitting receipts and exact terminal IDs. The native inspection traverses physical connector references and checks expected components. A full building graph is not claimed unless this audit succeeds.
- **Cross-discipline clearances:** added explicit project-supplied separation rules and 3D riser-envelope comparisons. Rules must identify their design basis and source. This checks only submitted risers; it is not a whole-building clash scan or code-derived separation schedule.
- **FreeCAD:** compiler targets the live `freecad.create_mep_route_3d` tool to create hollow Part geometry.
- **AutoCAD:** compiler targets the live `autocad.create_mep_riser_solid` tool to create hollow 3D solids.
- **BIMCraft:** compiler discovers the live `pipe`/`duct` command, validates its pinned local parameter contract, undoable edit registration, active-project type inventory and 3D point support before compiling `bimcraft.execute`.
- FreeCAD, AutoCAD and BIMCraft are explicitly **geometry/run creation only** at this stage. Their current contracts do not establish native connector graphs, branch/fitting receipts, whole-host obstruction scans or connected-system readback. They must not be reported as equivalent to the Revit connected-network path.
- Integrated riser, Revit route, topology, native host route-plan and cross-discipline clearance results into the multi-storey MEP package. Missing inputs remain explicitly `not_submitted`; invalid or incomplete evidence fails closed.

### Regression coverage and CI correction

- Added/extended tests for Revit route compilation, exact connector bindings, stale types, shaft profile containment, hosted slab penetrations, linked-model blocking, route clearance scan identity/geometry/obstructions, native tee compilation and network audit argument binding.
- Added host compiler tests for FreeCAD, AutoCAD and BIMCraft live action schemas and their current geometry-only limits.
- Added topology and cross-discipline clearance tests, plus multi-storey MEP integration tests.
- Exact-head native connector workflow on `bea3472` exposed a source-test boundary mismatch after the Revit clearance schema was inserted before the selection schema. Corrected the schema boundary in `19a532c`.
- The next exact-head run exposed a Revit riser coordinate-transform test call that did not pass the now-required clearance-scan evidence. Corrected the fixture call in `ce6a630`; the test still exercises the invalid vertical-axis transform and does not bypass the clearance requirement.
- Latest native connector workflow for `ce6a630`: [53025233560](https://github.com/28royalpapi/Next3D/actions/runs/53025233560), **queued at handoff**. Planning-supervision [53025233573](https://github.com/28royalpapi/Next3D/actions/runs/53025233573), **queued**. Kaggle no-submit preflight [53025233534](https://github.com/28royalpapi/Next3D/actions/runs/53025233534), **in progress**. Recheck exact-head results before calling this checkpoint green.

### Still outstanding — do not overclaim

1. No installed Revit GUI session has yet produced route, fitting, connector-graph, shaft/opening and save-close-reopen acceptance receipts. CI compilation and source tests are not desktop acceptance.
2. The Revit branch/fitting implementation currently supports native tee creation; union, elbow, cross, reducers, transitions, valves, equipment and other junction types still require exact host actions and verified readback.
3. FreeCAD and AutoCAD create 3D hollow route geometry, but do not yet expose complete native MEP connector graphs, fitting/branch creation or receipt-bound connected-network readback.
4. BIMCraft has live pipe/duct run commands, but the current command contract does not expose a verified connector graph or fitting receipt. Electrical wire is not accepted as a 3D cross-storey route.
5. Shaft/slab and native solid-intersection clearance gates are currently implemented for Revit only. Equivalent full-geometry, active-document obstruction/opening inspections must be implemented against actual FreeCAD, AutoCAD and BIMCraft APIs before their riser actions can be treated as coordinated.
6. Cross-discipline clearance is currently an explicit-rule comparison of submitted vertical riser envelopes. It is not a full multi-storey route/branch clash engine across walls, slabs, beams, ceilings, fire compartments and linked models.
7. The universal topology contract validates graph incidence and fitting degree; it does not itself prove native connectivity. Revit's post-create physical connector audit is the separate evidence step.
8. No four-host live GUI acceptance has been captured. Do not mark MEP complete, promote these geometry-only hosts to connected-system status, or treat source tests as construction/design approval.

Next MEP implementation: complete native route/fitting readback in Revit under an installed host, then implement equivalent host-native obstruction/opening inspection and branch/network evidence in FreeCAD, AutoCAD and BIMCraft. Preserve explicit approval, rollback, exact document/session binding and fail-closed receipts.


### Follow-up MEP test-fixture corrections — current checkpoint

- After the preceding handoff entry, corrected the non-tee fitting test to use a valid two-branch union topology, so the test reaches the intended unsupported-native-fitting guard instead of failing earlier on an invalid degree-three union.
- Corrected the closed-network audit fixture to include the receipt-bound native route element in its fresh connector inventory. The production audit's requirement that every receipt-bound element appear in the fresh catalogue remains unchanged.
- Latest code/test head: `f013a965c551339bcd789a37c4dafab9e0231825`.
- Exact-head native connector workflow [53025368601](https://github.com/28royalpapi/Next3D/actions/runs/53025368601) is **in progress**; planning-supervision [53025368572](https://github.com/28royalpapi/Next3D/actions/runs/53025368572) is **pending**; Kaggle no-submit preflight [53025368664](https://github.com/28royalpapi/Next3D/actions/runs/53025368664) is **in progress**. The prior exact-head connector run [53025310971](https://github.com/28royalpapi/Next3D/actions/runs/53025310971) failed on the two fixture issues just corrected and is not a pass. Recheck the current runs before reporting green.


## 1 January 2027 — standalone structural workspace boundary and native architecture release

Latest verified implementation checkpoint before this handoff: `539ff29ad574f07aa679440af610fefc5b9459dd` on `nextai-phase3-action-planning-20261228`.

PR #25 remains open and **draft**. Do not merge or mark ready from this checkpoint.

### Product execution boundary now encoded in runtime, UI and docs

- **Standalone NextAI workspace:** owns structural design intake, engineering rules, project/code-basis context, external calculation-candidate intake, completeness/provenance validation, and reviewable structural member/reinforcement intent.
- The MCP structural drawing-intent tool no longer accepts a native host selector. Its successful result is `workspace_structural_drawing_intent_prepared`, targets `nextai_standalone_workspace`, reports `native_host_execution_available=false`, lists all four native hosts as deferred, and does not permit native mutation, engineering approval or issue-for-construction.
- **AutoCAD, Revit, FreeCAD and BIMCraft:** retained as architecture-only native integrations for this release. Imported model context may be used read-only; that does not permit native structural writes.
- Desktop UI, README, structural design overview, capability matrix and this handoff distinguish architecture-host operations from standalone workspace structural workflows. The desktop copy also makes clear that the black viewport is not proof of a finished workspace-native modelling engine.
- **BIMCraft hardening:** structural beam/column/footing/rebar command IDs are rejected; structural floors, structural types/parameters, structural schedules and structural tags are rejected; generic edits targeting an existing structural object are blocked after a read-only element-inventory query; unknown target IDs fail closed; internal script batches apply the same restrictions. The raw generic `script` tool is no longer advertised as a public AI tool, while the internal approved architectural floor-plan builder retains its internal script path.
- **Revit architectural floors:** the floor-plan builder explicitly reads `FLOOR_PARAM_IS_STRUCTURAL`, fails if the parameter is absent or read-only, sets it to non-structural when needed, regenerates and verifies the persisted floor remains non-structural. Revit architectural design columns remain `StructuralType.NonStructural`.
- AutoCAD, Revit and FreeCAD typed dispatchers have regression checks that they expose no native structural-member/rebar creation routes in this release. FreeCAD's floor-plan contract continues to mark structural design as not included.
- Multi-storey MEP clearance regression fixture corrected at `9a1c352`: the fixture now places the two 100 mm risers 50 mm apart edge-to-edge against a 100 mm rule. The clearance implementation was not weakened.

### Exact-head CI evidence

For checkpoint `539ff29`:

- Native connector workflow [53091237788](https://github.com/28royalpapi/Next3D/actions/runs/53091237788) — **PASS**. Windows standalone desktop/shared gateway, MCP server, MCP stdio/tool discovery, AutoCAD 2027 adapter, Revit 2021–2027 adapters, typed host handoff and FreeCAD connector syntax all passed.
- Planning-supervision workflow [53091237777](https://github.com/28royalpapi/Next3D/actions/runs/53091237777) — **PASS**.
- Live UI capture contract [53091237754](https://github.com/28royalpapi/Next3D/actions/runs/53091237754) — **PASS**.
- BIMpedia Clinic source audit [53091237755](https://github.com/28royalpapi/Next3D/actions/runs/53091237755) — **PASS**.
- buildingSMART Duplex four-model audit [53091237831](https://github.com/28royalpapi/Next3D/actions/runs/53091237831) — **PASS**.
- buildingSMART Duplex discipline-separated views [53091237782](https://github.com/28royalpapi/Next3D/actions/runs/53091237782) — **PASS**.
- VTT BIM4LCA archive index [53091237816](https://github.com/28royalpapi/Next3D/actions/runs/53091237816) — **PASS**.
- Kaggle no-submit preflight workflow [53091237745](https://github.com/28royalpapi/Next3D/actions/runs/53091237745) — workflow execution **PASS**, but the embedded training receipt is **BLOCKED**; see below.
- Pinned IFC audit [53091237770](https://github.com/28royalpapi/Next3D/actions/runs/53091237770), WBDG two-storey MEP [53091237774](https://github.com/28royalpapi/Next3D/actions/runs/53091237774) and West Riverside review views [53091237833](https://github.com/28royalpapi/Next3D/actions/runs/53091237833) were still in progress at the last check. Re-query before treating them as complete.

CI is compilation and automated contract evidence only. It is **not** installed AutoCAD/Revit/FreeCAD/BIMCraft GUI acceptance.

### Phase 3 Kaggle / GPU gate — still blocked

The latest no-submit receipt for checkpoint `539ff29` was produced by workflow [53091237745](https://github.com/28royalpapi/Next3D/actions/runs/53091237745). It records:

- Kaggle authentication: `success`.
- `phase3_dataset_private_list_verified=false`.
- `phase3_dataset_downloaded=false`.
- `dataset_manifests_inspected=[]`.
- `training_kernel_push_attempted=false`.
- `gpu_training_started=false`.
- Required target: 6,000 updates; expected cumulative optimizer steps 22,000; split counts 2,400 / 298 / 298.
- Blockers: `PHASE3_DATASET_NOT_FOUND_IN_KAGGLE_MYPRIVATE_LIST` and `PHASE3_DATASET_NOT_VERIFIED_AS_PUBLISHED_AND_PRIVATE`.

The repository's Phase 3 planning-dataset runbook also says the paired corpus is incomplete: the same-building eight-sheet architecture/electrical/HVAC/plumbing set, reviewed host-paired plans, exact live capability catalogues, human approvals, and the complete family-isolated 2,400/298/298 corpus are not yet admitted. The tracked reference inventory is partial and explicitly does not constitute positive native action traces. Do not generate a substitute dataset from a few previews, fabricate records/reviews, relax the manifest builder, or submit the T4 kernel to consume quota. First finish and review the required corpus, build its write-once manifest/SFT, publish the exact dataset privately to the authenticated Kaggle account, then re-run preflight. A green preflight workflow is not a training PASS.

### Structural calculation status — no code-verified solver claim

The normative structural method registry at `training/nextai/operator_phase3/structural_calculation_method_library.v1.json` still has `method_packs=[]` (zero admitted verified method packs). Current structural contracts perform workflow, completeness, identity and provenance validation; they are not an independently verified numerical BS 8110 / Eurocode solver. Do not claim code-compliant numerical beam/column/slab/foundation design, verified reinforcement sizing or issue-for-construction output until exact code editions, clauses/equations, applicability, units/ranges, load combinations, calculation traces and independent benchmarks are reviewed and admitted.

### Workspace modelling and installed-host acceptance still outstanding

- The black central viewport uses the native geometry snapshot/rendering path and selection routing; it is not yet a complete standalone CAD/BIM modelling viewport for workspace-generated structural/architectural geometry. Do not describe it as already capable of autonomously creating every arbitrary building or structural model.
- Installed desktop acceptance remains outstanding: real create/edit/select/undo/save/close/reopen and independent geometry/semantic readback in AutoCAD, Revit, FreeCAD and BIMCraft. Build and source tests do not prove those workflows.
- Architecture functionality itself remains bounded by the exact implemented host tools and outstanding acceptance. The current release boundary does not claim every architecture workflow is complete in every supported version.
- Native structural member creation, structural drawing mutation and reinforcement/rebar editing in all four native hosts remain deferred and unavailable in this release.
- Full MEP and staircase host acceptance and broader coordinated system coverage remain outstanding as documented in the prior handoff sections.

### Next release work

1. Continue strengthening and testing the standalone workspace's own project geometry, preview/rendering and structural workflow without sending structural actions to native CAD/BIM hosts.
2. Complete architectural host acceptance for the supported AutoCAD, Revit, FreeCAD and BIMCraft routes, with real undo and persistence receipts.
3. Complete the reviewed Phase 3 planning corpus and publish it as a private Kaggle dataset; repeat no-submit preflight before any separately authorised 6,000-step submission.
4. Populate and independently verify normative structural method packs before enabling numerical structural design claims.
5. Recheck the still-running source audit workflows above and append their final evidence here.



## 1 January 2027 follow-up — runtime method-pack admission gate

Checkpoint for this entry: `fc9aac07bd95fc79e05c7e0db0c06441aca1c262`.

The MCP structural calculation candidate validator now consults the actual method-pack JSON embedded in the MCP assembly. It no longer treats candidate-supplied clause strings and source hashes as adequate proof of a verified structural method.

- The runtime registry exposes the installed registry status, verified-pack count and, for each admitted pack, the pack ID/content SHA, member family, exact code profile, standard title, edition and National Annex identity/edition.
- A member's reported PASS checks must bind to one `admission_status=verified` pack whose pack ID and content SHA match, whose member family matches the beam/column/slab-system route, and whose exact code profile, standard title, edition, National Annex ID and edition match the project design basis.
- Each reported PASS must then resolve its method reference ID and exact clause/subclause to the selected pack, and resolve the clause's source document ID to the exact source reference and source-document SHA-256 in that same pack.
- A source hash, an external-model clause string, or a pack label by itself is not admission evidence.
- The method-library lookup now checks exact National Annex edition as well as profile/title/standard edition/annex ID/member family. It preserves the existing `method_packs` array response shape and returns pack hashes separately in `method_pack_hashes`.
- With the installed registry still containing `method_packs=[]`, numerical structural candidates are deliberately returned as `candidate_blocked`, and structural member/reinforcement drawing intent is blocked. This is the correct current behaviour; the feature is not a code-verified numerical solver.
- No training curriculum, Phase 3 manifest, split, pinned dataset or immutable training source was changed to make this work.

### CI after method-pack gate changes

- Planning-supervision passed on `ac59c826` and again on `fc9aac07` (run [53092400541](https://github.com/28royalpapi/Next3D/actions/runs/53092400541)).
- FreeCAD syntax/typed handoff passed in the current connector run [53092400516](https://github.com/28royalpapi/Next3D/actions/runs/53092400516).
- Windows desktop/MCP/AutoCAD/Revit build and MCP smoke are still running in [53092400516](https://github.com/28royalpapi/Next3D/actions/runs/53092400516) and duplicate run [53092396118](https://github.com/28royalpapi/Next3D/actions/runs/53092396118). Do not mark the current head fully green until they finish.
- A previous build failure was a missing `System.IO` import for `IOException`; corrected in `76eb701`. The next build exposed missing explicit `System.Security.Cryptography` and `System.Text` imports for the separate pack-hash response; corrected in `fc9aac0`. Verify the next exact-head run rather than inferring success from the fixes.
- The latest no-submit preflight [53092400584](https://github.com/28royalpapi/Next3D/actions/runs/53092400584) completed as a workflow but its receipt remains `BLOCKED`: authenticated Kaggle account does not list `habeeblateef/nextai-phase3-planning-supervision-6000`; manifest inspection, download, kernel push and GPU training all remain false. No GPU run has started.

The overall release boundary, native host GUI acceptance limitations, incomplete reviewed paired corpus, empty method registry, workspace viewport limitations, and deferred native structural scope from the previous handoff remain in force.

## 1 January 2027 — refreshed exact-head checkpoint

Checkpoint inspected at 06:22 WAT: `fefad5cb3a1a4a15d242d2c57ff4feaa65c23b70` on `nextai-phase3-action-planning-20261228`; PR #25 remains open and draft. No merge or training submission was performed.

### Product boundary confirmation

- README, Windows desktop README, capability inventory and MCP server instructions consistently place structural workflow in the standalone NextAI workspace and retain AutoCAD, Revit, FreeCAD and BIMCraft as architecture-only native integrations for this release.
- Native structural-member writes, structural drawing mutation and reinforcement/rebar edits remain disabled/deferred in all four hosts.
- The current desktop's black central viewport is still explicitly a shell/read-only native-geometry projection; it is not a completed standalone CAD/BIM geometry modeller. Do not claim arbitrary standalone building/structural modelling is finished.
- Structural numerical design remains blocked until verified normative method packs are admitted; current registry has zero verified packs.

### Exact-head CI recheck

For `fefad5cb3a1a4a15d242d2c57ff4feaa65c23b70`:

- Planning-supervision and trainer curriculum workflow [53093755393](https://github.com/28royalpapi/Next3D/actions/runs/53093755393): **PASS**.
- Typed host action handoff + FreeCAD adapter syntax job in native connector workflow [53093755395](https://github.com/28royalpapi/Next3D/actions/runs/53093755395): **PASS**.
- Windows desktop/shared gateway and MCP build + stdio discovery steps in [53093755395](https://github.com/28royalpapi/Next3D/actions/runs/53093755395): **PASS**. AutoCAD 2027 compilation had started and Revit 2021–2027 adapter compilation was still in progress at the last observation. Do not mark the complete native connector workflow green until both finish.
- BIMpedia Clinic [53093755468](https://github.com/28royalpapi/Next3D/actions/runs/53093755468), buildingSMART Duplex four-model audit [53093755517](https://github.com/28royalpapi/Next3D/actions/runs/53093755517), live UI capture contract [53093755392](https://github.com/28royalpapi/Next3D/actions/runs/53093755392), and VTT BIM4LCA archive index [53093755394](https://github.com/28royalpapi/Next3D/actions/runs/53093755394): **PASS**.
- Pinned IFC audit [53093755401](https://github.com/28royalpapi/Next3D/actions/runs/53093755401), WBDG MEP views [53093755390](https://github.com/28royalpapi/Next3D/actions/runs/53093755390), Duplex discipline views [53093755422](https://github.com/28royalpapi/Next3D/actions/runs/53093755422), and West Riverside views [53093755404](https://github.com/28royalpapi/Next3D/actions/runs/53093755404): **in progress** at last observation.

### Kaggle preflight receipt — actual artifact inspected

Workflow [53093755399](https://github.com/28royalpapi/Next3D/actions/runs/53093755399) completed its no-submit preflight job successfully and uploaded artifact [18383128673](https://github.com/28royalpapi/Next3D/actions/runs/53093755399/artifacts/18383128673). The downloaded JSON receipt says:

- `status=BLOCKED`; `training_submission_allowed=false`.
- Kaggle authentication succeeded, but the private Phase 3 dataset was not found in the account's private dataset list.
- No dataset download or manifest inspection occurred.
- No training-kernel push was attempted and GPU training did not start.
- Required training target remains 6,000 updates, 22,000 cumulative optimizer steps, with 2,400 / 298 / 298 train/validation/test split counts.
- Exact blockers: `PHASE3_DATASET_NOT_FOUND_IN_KAGGLE_MYPRIVATE_LIST` and `PHASE3_DATASET_NOT_VERIFIED_AS_PUBLISHED_AND_PRIVATE`.

A successful no-submit workflow is not a training pass. Do not submit the kernel or consume GPU quota until the complete reviewed corpus is built, privately published, downloaded and manifest-verified, and a fresh preflight explicitly allows submission.

### Next implementation focus

1. Build out the standalone workspace's own geometry/model representation and reviewable preview/execution path; do not send structural writes to native hosts.
2. Continue architecture-only native integration work and obtain actual installed-host acceptance receipts, not just compilation.
3. Complete the human-reviewed, source-grounded Phase 3 planning corpus and Kaggle publication/preflight.
4. Keep the verified structural method-pack admission gate fail-closed until normative methods and independent benchmarks are admitted.

### Follow-up exact-head CI completion

After the checkpoint above, native connector workflow [53093755395](https://github.com/28royalpapi/Next3D/actions/runs/53093755395) completed **PASS**. Both jobs passed, including Windows standalone desktop/shared gateway build, local MCP server build and stdio tool discovery, AutoCAD 2027 adapter compilation, Revit 2021–2027 adapter compilation, typed host handoff tests and FreeCAD adapter syntax checks. This remains automated build/contract evidence, not installed-host GUI acceptance.

The source-audit runs [53093755401](https://github.com/28royalpapi/Next3D/actions/runs/53093755401), [53093755390](https://github.com/28royalpapi/Next3D/actions/runs/53093755390), [53093755422](https://github.com/28royalpapi/Next3D/actions/runs/53093755422), and [53093755404](https://github.com/28royalpapi/Next3D/actions/runs/53093755404) were still in progress at the subsequent check. Recheck them before reporting source-audit completion.

The handoff-only documentation commit following the code head is `f2e755d06b5ef98116aff5139bf26824b964868d`; no application source code changed in that documentation commit.


## 1 January 2027 — transient VTT source-read failure investigation

Checkpoint before this fix: d3e08b8459ed1f5c7cfd1b35baf0c68938934529 on nextai-phase3-action-planning-20261228; PR #25 remains open and draft.

- Exact PR-head Windows/native connector run [53093947661](https://github.com/28royalpapi/Next3D/actions/runs/53093947661): **PASS**, including Windows standalone desktop/shared gateway, local MCP server and stdio discovery, AutoCAD 2027 adapter compilation, Revit 2021–2027 adapter compilation, typed host handoff and FreeCAD syntax checks.
- Exact PR-head planning-supervision run [53093947769](https://github.com/28royalpapi/Next3D/actions/runs/53093947769): **PASS**.
- VTT BIM4LCA archive-index run [53093947620](https://github.com/28royalpapi/Next3D/actions/runs/53093947620): **FAIL only at the remote HTTP range-read step**. The parser's three unit tests passed. The HTTPS connection to the VTT archive origin was reset during a tail-range request (ConnectionResetError: [Errno 104] Connection reset by peer). The failure is a transient source transport failure, not evidence that the archive contents or ZIP parser are invalid.
- The VTT indexer now retries only bounded transient URL/connection failures and temporary HTTP statuses (408/425/429/500/502/503/504), with exponential backoff and four maximum attempts. Invalid Content-Range, non-206 responses, mismatched ranges, changed archive sizes, malformed ZIP structures and short reads remain hard failures. Regression tests cover recovery after a TLS reset, non-retryable transport errors and the retry ceiling.
- Kaggle no-submit preflight run [53093947562](https://github.com/28royalpapi/Next3D/actions/runs/53093947562) completed and uploaded receipt [18383636559](https://github.com/28royalpapi/Next3D/actions/runs/53093947562/artifacts/18383636559). The receipt is **BLOCKED**: authentication succeeded, but habeeblateef/nextai-phase3-planning-supervision-6000 was not found in the account's private dataset list; no dataset download, manifest inspection, kernel push or GPU training occurred. Required budget remains 6,000 additional updates / 22,000 cumulative with 2,400 / 298 / 298 splits.
- Kaggle's published staff guidance says the weekly GPU quota resets Saturday 00:00 UTC (01:00 WAT). Actual account quota/reset countdown must still be read from the signed-in Kaggle account page; this repository cannot infer the account's remaining hours from a CI authentication result.

This checkpoint records the cause and the implementation change; rerun the affected workflow and verify its exact-head result before marking the VTT archive index green. No Kaggle training was submitted.


## 2027-01-01 — standalone workspace structural concept path

### Product boundary

- Next3D is the product; NextAI is its conversational operator. The black standalone workspace is the primary drawing/model surface and does not require AutoCAD, Revit, FreeCAD or BIMCraft to be open.
- AutoCAD, Revit, FreeCAD and BIMCraft remain architecture-only native integrations. Hidden typed host tools continue to require the existing approval/receipt/readback flow. Do not delete these adapters or expose host toolbars in the standalone workspace.
- Structural member/rebar actions must not be queued to any of the four native hosts. Structural geometry is stored and rendered in the standalone workspace only.

### Workspace structural scene

- Local scene path: `%LOCALAPPDATA%\NextAI\handoff\workspace\structural-scene.json`. The store uses an atomic local write and a SHA-256 envelope; readback checks the inner scene hash and receipt scene ID/time.
- MCP scene tools: `nextai.workspace_structural_scene_status`, `nextai.publish_workspace_structural_scene`, and `nextai.clear_workspace_structural_scene`. Calculation-candidate publication re-runs the existing source/document/code-basis and candidate validator; it cannot bypass the verified-method-pack gate.
- Blank-project conceptual tools: `nextai.prepare_workspace_structural_project` validates the user brief and returns the exact `project_json_sha256`; `nextai.publish_workspace_structural_concept` requires the same raw brief and an external candidate echoing that hash and selected provider/model IDs.
- Project brief requires millimetre units, a simple footprint polygon, 1–100 strictly increasing explicit floor/roof elevations, jurisdiction/code/edition, structural system, selected external provider/model and explicit data-sharing consent.
- Concept candidate currently supports beams/columns (explicit 3D centreline plus rectangular section) and slabs (explicit horizontal polygon and thickness). The scene store validates type/level identity, finite coordinates, section dimensions, column level-to-level continuity, beam/slab placement and footprint containment; it builds wireframe geometry only.
- Conceptual scene flags are fixed to `conceptual_only=true`, `calculation_verified=false`, `engineering_design_approved=false`, `issue_for_construction=false`, `native_host_execution_available=false`, and `native_mutation_permitted=false`. No loads, capacities, stability, deflection, punching shear, rebar design or code compliance are calculated by this route.
- Geometry budgets: up to 5,000 members; 20,000 reinforcement paths; 4,096 vertices/bar; 200,000 total reinforcement vertices; 200,000 conceptual wireframe vertices; and 400,000 conceptual wireframe edges. Scene file cap is 16 MiB. Conceptual mesh edges are checked against the source project footprint at publish and readback. The desktop polls the selected viewport using its existing two-second refresh timer.

### Structural calculation gate

The structural normative method library still has zero admitted verified method packs. Do not claim BS 8110/Eurocode numerical verification or issue construction drawings from incomplete method packs. Independent benchmark traces, exact code editions/National Annexes and an admitted method registry remain required. Concept geometry is a separate draft path; it must never be promoted to verified calculation output by labeling.

### Architecture acceptance

The recent Windows/native connector workflow has previously passed desktop/MCP build, MCP stdio discovery, AutoCAD 2027 build, Revit 2021–2027 builds, typed handoff and FreeCAD syntax/contract checks. These are build/contract results only. Installed-host GUI operations, select/create/edit, undo, save, close/reopen remain outstanding before claiming native architectural acceptance across all versions.

### Phase 3 training and Kaggle

Keep the approved training configuration at 6,000 additional updates / 22,000 cumulative and the 2,400/298/298 split. The latest confirmed no-submit Kaggle preflight receipt is blocked because the private Phase 3 dataset is not visible to Kaggle; repository audit also found no assembled Phase 3 JSONL/Parquet/archive splits and the assembly runbook lists incomplete reviewed source bundles. Do not submit a kernel, download data or start GPU training until the correct reviewed corpus, manifests, source hashes and split isolation pass. Do not weaken the gate or fabricate training records.

### Verification note

After the latest scene-store and project-brief updates, re-run the exact-branch Windows/MCP connector workflow and inspect its job logs. A workflow marked green may still contain a blocked Kaggle preflight receipt; inspect the artifact contents and training permission fields separately. Preserve the draft status of PR #25; do not merge or mark ready without user direction.


## 2027-01-01 — architecture-only Phase 3 training track

- Commit \`7427ef042500da1dfabb8583400625f31e9ccc44\` introduced a separate architecture-only profile, source-rights register, semantic geometry validator and SFT wrapper. It is an implementation path, not a completed dataset or trained operator.
- The architecture curriculum target is 6,000 additional optimizer steps / 22,000 cumulative, with 2,400 train, 300 validation and 300 held-out test records. This is 600/75/75 independent source-building groups, each paired across AutoCAD, Revit, FreeCAD and BIMCraft.
- The exact student is Qwen/Qwen3.5-0.8B with image-input support and a Q8 vision projector. Training must still pass the image-conditioned forward/backward smoke gate.
- Semantic records explicitly encode external perimeter vs internal partition, room classes, openings/host walls/connectivity, stairs/flights/landings, dimension evidence, scale status, confidence and unknowns. Visual wall interpretation must never assert load-bearing status.
- Source register candidates are not yet admitted. The small CC-BY-4.0 floor-plan/DXF sample and CC0 Innerscene previews remain candidates pending source ownership, original-byte, semantic-label and four-host review. Amatect CC-BY-SA 3.0 remains under page/coordinate/semantic review. CubiCasa5K and FloorPlanCAD are non-commercial; Structured3D and RPLAN need access/terms review; ResPlan has conflicting license metadata; AntPlan is non-commercial.
- Do not build a PASS manifest, attach a private Kaggle dataset, submit a kernel or start GPU training while no source is APPROVED_FOR_TRAINING and no complete paired architecture corpus exists.
- The existing mixed-domain Phase 3 path and separate 30k candidate remain unchanged. The new explicit CLI mode is \`--phase3-architecture-only\` and binds to its own source dataset and profile hash.
- Existing native UI evidence is narrow: FreeCAD Draft Rectangle and BIMCraft Door/Wall examples have controlled receipts; these are not end-to-end reference-plan reconstructions. AutoCAD and Revit do not yet have matching accepted full-plan reconstruction evidence. No four-host architectural reference redraw acceptance is claimed.


## 2027-01-01 — Phase 3 architecture-only drawing operator track

- Latest architecture-only training implementation code is pinned at \`aea0e7e97dfe791d8df287c380ddf6a416cd9168\`. The separate Kaggle notebook must fetch this immutable revision; do not point it at a moving branch.
- \`architecture_operator_profile.v1.json\` defines a 6,000-additional-update / 22,000-cumulative architecture-only curriculum. Target source records are 2,400 train / 300 validation / 300 held-out, grouped into 600 / 75 / 75 independent buildings, with one independent host-specific record per AutoCAD, Revit, FreeCAD and BIMCraft for each group.
- The architecture task prompt explicitly teaches reconstruction of the visible reference: external perimeter, internal partitions, room polygons/classes, door/window host walls and connectivity, stair flights/turns/landings, dimensions/scale evidence, source location, confidence, unknowns and conservative native action planning. It instructs the model not to redesign a reference and not to infer load-bearing from appearance.
- Source dataset manifests identify \`task_family=architectural_plan_interpretation\`, architecture-only scope, excluded task families, rights-register fingerprint, exact original source file hashes and split fingerprints.
- A training record is rejected unless its original file path, exact SHA-256, source project, source revision and source ID match exactly one per-file entry in the repository-pinned rights register. No source file is currently approved; candidate dataset declarations are not proof of ownership or permission.
- \`kaggle-operator-phase3-architecture-6000/nextai_phase3_architecture_operator_6000.ipynb\` is a separate private T4 training notebook. It checks for the architecture-only dataset before model loading, verifies source rights/manifest and Phase 2 adapter lineage, performs a zero-optimizer-step multimodal image forward/backward smoke test, then requests exactly 6,000 architecture-only updates. It is a prepared notebook, not a submitted or completed Kaggle run.
- \`phase3_architecture_kaggle_preflight.py\` and its workflow are strictly no-submission. They only check the private dataset listing, download an already-published dataset for byte/manifest validation, and emit a receipt. They must never run \`kaggle kernels push\`.
- The existing mixed-domain \`nextai_phase3_native_operator_6000.ipynb\` remains separately pinned to the same immutable trainer code. Do not use its multi-family dataset for the architecture-only run.
- Neither the architecture-only dataset nor the 4-host architectural redrawing acceptance is complete. No source is yet admitted for training, no new Phase 3 training kernel has run, and the existing native evidence does not prove full reference redraw in all four installed applications. A successful validator/CI fixture must not be represented as native application acceptance.


## 2027-01-01 — Multi-storey architecture geometry and converter isolation

Implementation checkpoint at branch head `a17aa6272edcd8299e68f96e603f64c8efc1cc94` (PR #25 remains open and draft; do not merge or mark ready).

### Changes pushed

- `b294f55bc0fefded7b7ad821b5a1655bbf33e189`: introduced `nextai.phase3.architectural-geometry.v2`. Added explicit building levels and independent coordinate frames per source sheet; wall, space, opening and dimension records are tied to a declared level and matching source sheet. Room adjacency and door/window connections cannot cross levels. Circulation edges distinguish same-level openings from cross-level stair connections.
- `b2286c31d179bffe046b5c26d79c31f0da794bb6`: corrected a regression-test assertion after the first CI run exposed the test-message mismatch. The validator was retained; no gate was weakened.
- `e4663134a2ec440069da6b62d1f1956ae78b24b6`: restored `prepare_action_plan_sft.py` byte-for-byte to the immutable mixed-domain source revision (Git blob SHA `99b9cb221e39a864cec90c5860e38c2c5ac0f3f7`). Added `prepare_architecture_operator_sft_impl.py` as the separate architecture-only converter and changed `prepare_architecture_operator_sft.py` and its tests to use it.
- `d847e4cee6c2f62a9eea021e59fb52bcbe3285c5`: pinned the architecture-only Kaggle notebook and its test to the isolated converter source; extended architecture-preflight path filters to watch both architecture-only SFT files.
- `13561088d0d9e6d1904fde51df082a8fa0d2b15a`: require every stair flight and landing to include its own source location and bind it to the coordinate frame of its assigned level. Added negative tests for incorrect floor-sheet provenance and a guard that architecture SFT cannot import the mixed-domain converter.
- `88d5d4d16928bafaeefdab273a4a416abe6e72e9`: extended the architecture-only model prompt, profile and this handoff to teach exact stair-flight/landing source-sheet provenance.
- `a17aa6272edcd8299e68f96e603f64c8efc1cc94`: updated the architecture-only Kaggle notebook's immutable `SOURCE_COMMIT` and its unit test to pin `88d5d4d16928bafaeefdab273a4a416abe6e72e9`.

The v2 contract deliberately keeps a floor's image/drawing coordinate frame separate from other floor sheets unless a verified transform exists. Unknown elevations/scales remain unknown; they must not be fabricated. A dog-leg stair must identify its from/to levels and the source sheet for each flight and landing.

### Exact-head verification

- Planning supervision, dataset conversion, trainer curriculum and architecture geometry tests: [run 53118266060](https://github.com/28royalpapi/Next3D/actions/runs/53118266060) — passed on PR head `a17aa6272edcd8299e68f96e603f64c8efc1cc94`. The log includes the new stair-flight source-sheet, stair-landing source-sheet and converter-isolation tests; the complete test command suites reported no failures.
- Architecture-only Kaggle no-submission preflight: [run 53118266080](https://github.com/28royalpapi/Next3D/actions/runs/53118266080) — workflow passed, but the receipt is **BLOCKED**: Kaggle account authentication passed; private architecture dataset was not found/listed or downloaded; no GPU training started; `training_submission_allowed=false`. The source register still has zero files explicitly approved for training.
- Mixed-domain Phase 3 Kaggle preflight: [run 53118266053](https://github.com/28royalpapi/Next3D/actions/runs/53118266053) — workflow passed its immutable source pin, Phase 2 lineage, notebook syntax/T4 metadata and account checks; its receipt is also **BLOCKED** because the separate planning-supervision dataset is not published/visible in the Kaggle private dataset list.
- Read-only UI capture contract: [run 53118266193](https://github.com/28royalpapi/Next3D/actions/runs/53118266193) — passed on Windows and Ubuntu. This is capture/schema contract evidence, not installed-host reference redraw acceptance.
- Native connector workflow: [run 53118266124](https://github.com/28royalpapi/Next3D/actions/runs/53118266124) — typed handoff and FreeCAD adapter syntax job passed; Windows desktop/MCP/AutoCAD/Revit compile job was still running at the last inspection. Treat as build/contract evidence only.
- Additional source-view/index runs: [four-model source audit 53118266054](https://github.com/28royalpapi/Next3D/actions/runs/53118266054) and [VTT archive index 53118266087](https://github.com/28royalpapi/Next3D/actions/runs/53118266087) passed; [WBDG two-storey source/view job 53118266063](https://github.com/28royalpapi/Next3D/actions/runs/53118266063) and [pinned IFC source audit 53118266118](https://github.com/28royalpapi/Next3D/actions/runs/53118266118) were still running. These workflow outcomes do not themselves approve source rights or admit training files.

### Remaining hard blockers — do not infer completion

- Architecture-only corpus: zero source files are currently admitted/approved for training; the architecture dataset is not published to Kaggle. No Phase 3 architecture weights or optimizer updates have been produced. No training kernel was submitted and no GPU run started.
- Dataset target remains 2,400 train / 300 validation / 300 held-out records from 600 / 75 / 75 independent source-building groups, paired across AutoCAD, Revit, FreeCAD and BIMCraft. Source ownership/licence evidence and independently reviewed source-file semantics are required before admission.
- After the rights-cleared corpus exists: assemble and hash the exact four-host records, publish the private dataset, obtain a passing preflight, run the multimodal image-conditioned zero-step smoke test, then perform exactly 6,000 architecture-only optimizer updates with the Phase 2 lineage and 22,000 cumulative-step receipt intact.
- Held-out image reconstruction/generalisation is not yet evaluated. No actual end-to-end architectural reference redraw/edit/undo/save/close/reopen acceptance is claimed in AutoCAD, Revit, FreeCAD or BIMCraft. Passing CI fixtures and adapter builds are not host acceptance.
- Structural implementation is intentionally not expanded in this architecture-focused checkpoint; structural design remains the next discipline after architecture acceptance.



## 2027-01-01 — IFC architecture-view diagnostics and stair-flight recovery

Implementation checkpoint at code head `a598a3635b7744c37cdb07d6db34d790c6859b81`. PR #25 remains open and draft. Do not merge or mark ready from this checkpoint.

### Renderer improvements

- `87833d9d9e697474deb180acd327e1d3c5fa8f0f`: added an IFC model-derived architecture diagnostic renderer. Door, window and stair object locations are computed from their real world-geometry XY bounding-box centres. Room labels can show IFC space XY bounding-box extents, explicitly labelled as **model bounding boxes, not drawing dimensions**. PNG/SVG outputs identify their source model and are explicitly marked as review projections, not construction drawings.
- `d467d8eca2aede0f52dae38cc24cae290e253236`: fixed the finite-coordinate helper import and multiline room-label formatting; added tests.
- The first render showed door/window locations but zero stair markers. Inspection of the pinned Duplex IFC found the two `IfcStair` objects are aggregate containers without their own renderable representation; their two `IfcStairFlight` children own the tread/riser geometry.
- `8c1e3fe9eeaac453439e9f538e6cc59ac9a944c0`: renderer now follows `IfcRelAggregates` from assigned `IfcStair` parents and extracts the actual `IfcStairFlight` geometry. Added a regression test with an unrenderable stair parent and a renderable flight child.
- `c7fd5a1c0bfc267246d5ebc35a85f5effad5e8ad`: included the flight type in the plotted stair legend/count. Its first integration render caught a missing marker-symbol mapping.
- `a598a3635b7744c37cdb07d6db34d790c6859b81`: added the `IfcStairFlight` marker symbol mapping and a test requiring it to match the parent stair marker symbol.

All marker positions are IFC geometry bounding-box centres, not drawn door/window symbols, opening swing arcs, or certified stair outlines. Room bbox extents are not source dimension strings. Do not train on these rendered projections as if they were authored construction drawings.

### Exact-head verification at `a598a36`

- Planning dataset/conversion/trainer integration: [push run 53119689902](https://github.com/28royalpapi/Next3D/actions/runs/53119689902) — passed.
- Architecture-only Kaggle preflight: [PR run 53119696597](https://github.com/28royalpapi/Next3D/actions/runs/53119696597) — workflow passed, receipt is **BLOCKED**. Kaggle auth passed; the private architecture dataset is not visible; no source files are approved; `training_submission_allowed=false`; `gpu_training_started=false`.
- Mixed Phase 3 Kaggle preflight: [push run 53119689951](https://github.com/28royalpapi/Next3D/actions/runs/53119689951) — workflow passed, its separate planning dataset is not visible; receipt is **BLOCKED** with `PHASE3_DATASET_NOT_FOUND_IN_KAGGLE_MYPRIVATE_LIST`.
- UI capture contract: [PR run 53119696518](https://github.com/28royalpapi/Next3D/actions/runs/53119696518) — Windows and Ubuntu passed.
- Native connector: [PR run 53119696584](https://github.com/28royalpapi/Next3D/actions/runs/53119696584) — typed host action/FreeCAD job passed; standalone NextAI desktop, local MCP server and AutoCAD/Revit adapter build steps reached final cleanup. Confirm final workflow conclusion before citing as a complete pass.
- Duplex model-derived review rendering: [push run 53119689927](https://github.com/28royalpapi/Next3D/actions/runs/53119689927) — IFC dependency install, Python compile and 11 host-independent renderer tests (including stair aggregate and marker mapping) passed; final source-download/tessellation/render/upload job was still running at handoff. Its output must be inspected before claiming the stair markers appear in generated images. A duplicate PR render is [run 53119696658](https://github.com/28royalpapi/Next3D/actions/runs/53119696658).

### Dataset admission and learning remain blocked

- The source register contains 10 candidates and zero production-training-approved sources. The buildingSMART Duplex entry is `CANDIDATE_REVIEW_REQUIRED` and `training_allowed=false`.
- Its immutable CC BY 4.0 IFC source file and SHA-256 are documented above in the 2027-01-01 source-candidate section. The two existing view PNGs are model-derived and too sparse to serve as standalone positive raster-to-vector training inputs.
- The preliminary visual review report is `training/nextai/operator_phase3/reference_images/BUILDINGSMART_DUPLEX_ARCHITECTURE_VISUAL_INSPECTION_2027-01-01.md`. It records the previous output PNG hashes, model-derived room/wall contents, and why conventional dimensions, opening symbols and full stair annotations are absent.
- No architecture-only dataset has been assembled or published to Kaggle. No Phase 3 image-conditioned smoke test or optimizer update has started; no architecture weights have been produced.
- No actual edit/undo/save/close/reopen reference reconstruction has been accepted in AutoCAD, Revit, FreeCAD or BIMCraft. Adapter builds, view overlays and CI fixtures are not live host acceptance.

Next work remains architectural: inspect the rerendered stair/door/window views, prepare genuine source-backed geometry annotations and four independent host action plans for rights-cleared sources, then build the full held-out dataset before any GPU submission. Structural scope remains deferred until architecture acceptance.



## 2027-01-01 — Final portrait Duplex diagnostic render and footer verification

Code head for this checkpoint: `8d78b7a831ad6c84de1d0de7be45d1709389acc9` (PR #25 still draft; handoff update commit follows).

- `bf4c62243da9cc477e41475c52d0ab6fe5245b5b`: fixed the architecture view title to use a real line break and changed the sheets to portrait layout; added a regression test.
- `8d78b7a831ad6c84de1d0de7be45d1709389acc9`: split the provenance/count footer into three lines and added a test that checks the warning, exact source hash, stair counts and “not drawing dimensions” text remain present.
- Final portrait render: [push run 53120442700](https://github.com/28royalpapi/Next3D/actions/runs/53120442700) — passed; artifact ID `18393603902`, SHA-256 `36346bfa338fb25c9d35c2453a6089e92f41793100a9a240c83af31d675168b9`. The images were downloaded and visually inspected. Both are 1800 × 2520 px, titles are correct and the provenance footer is fully visible.
- Final Level 1 output: 856 segments, 37 tessellated products, 103 assigned products; 6 door bbox-centre locators, 4 window locators, 2 actual `IfcStairFlight` bbox-centre locators, 10 room bbox extents. PNG SHA-256 `cbd019112d3c0975e5725f189bb11be102512d3d919ffd448616fa87c4d7c331`.
- Final Level 2 output: 1,316 segments, 45 tessellated products, 103 assigned products; 8 door locators, 18 window locators, zero stair flights assigned to that storey, 10 room bbox extents. PNG SHA-256 `98b70a8589790c72936fee040f4d388da0ea377cbab80c428af345846d028499`.
- The Level 1 stair locators are sourced from the actual aggregated `IfcStairFlight` child geometry. The unrenderable parent `IfcStair` objects remain in the skipped record. Level 2's zero stair-flight count is a storey-assignment observation, not evidence of absent stair connectivity.
- Some Level 1 room annotations remain visually crowded. There are still no source-authored dimensions, conventional opening swing arcs or complete annotated stair construction details. These remain diagnostic model projections, not construction drawings and not positive raster-to-vector training examples.

### Verification on code head `8d78b7a`

- Planning-supervision + trainer tests, push run [53120442616](https://github.com/28royalpapi/Next3D/actions/runs/53120442616) and PR run [53120446732](https://github.com/28royalpapi/Next3D/actions/runs/53120446732): passed.
- Mixed Phase 3 no-submit preflight, push run [53120442581](https://github.com/28royalpapi/Next3D/actions/runs/53120442581): workflow passed, but its receipt blocks because the private mixed-domain dataset is not visible.
- Architecture-only no-submit preflight, PR run [53120446786](https://github.com/28royalpapi/Next3D/actions/runs/53120446786): workflow passed, but the receipt is **BLOCKED**: Kaggle auth passed, no explicit source approvals, no private architecture dataset, `training_submission_allowed=false`, `gpu_training_started=false`.
- UI capture contract, PR run [53120446764](https://github.com/28royalpapi/Next3D/actions/runs/53120446764): Windows and Ubuntu passed.
- Native connector, PR run [53120446731](https://github.com/28royalpapi/Next3D/actions/runs/53120446731): typed host-action/FreeCAD checks passed; Windows standalone NextAI desktop plus AutoCAD 2027 and Revit 2021–2027 adapter compilation passed.
- buildingSMART Duplex original four-model source audit, PR run [53120446738](https://github.com/28royalpapi/Next3D/actions/runs/53120446738): passed.
- WBDG and West Riverside follow-on reviews were still running at handoff; do not count them as completed/approved sources unless their artifacts are inspected.

### Training and acceptance status does not change

The source register still contains 10 candidates and zero production-training-approved source files. The buildingSMART Duplex candidate remains `CANDIDATE_REVIEW_REQUIRED` and `training_allowed=false`. No Phase 3 dataset was published, no Kaggle kernel was pushed for training, no GPU run started, and no architecture weights were produced. No live reference redraw/edit/undo/save/close/reopen acceptance has been completed in AutoCAD, Revit, FreeCAD or BIMCraft. Adapter compilation is not live host acceptance.


## 2027-01-01 — Current Phase 3 acceptance checkpoint (14:03 WAT)

PR #25 remains open and draft. Current code head at this checkpoint: `8f269881dea247485141f7d71b777365747e89fd`. Do not merge or mark ready without the user's instruction.

### Live verified implementation and CI

- The 750-group MSD acquisition produced a verified source manifest with 600/75/75 building-group splits, 1,525 plan records, 3,050 retained source raster assets and six pinned Parquet shards. The active older workflow [53144922605](https://github.com/28royalpapi/Next3D/actions/runs/53144922605) completed source acquisition, split/hash checks, all 1,525 monochrome CAD-style plan renders and all 1,525 six-class geometry masks. It is still in the CPU perception-training step; no final training or upload receipt exists yet.
- Added `package_architecture_corpus_release.py`: it rejects drawing/mask misalignment, validates source/raster/Parquet hashes, building-group leakage, plan pairing, six-class labels/pixels and class coverage, packages all data and hashes, clean-extracts to a new directory, then repeats structural and byte verification. The README is included in the release file hash map.
- Added the independent, no-training corpus release workflow `.github/workflows/nextai-architecture-corpus-release.yml` so the corpus gate can complete separately from the slower CPU model-training step. First run [53148814386](https://github.com/28royalpapi/Next3D/actions/runs/53148814386) is queued. It has not yet produced a release ZIP or receipt.
- The shared floor-plan contract now includes `validate_room_circulation`: exactly one entry root per floor, a real exterior entry door on the ground floor, and reachability of every room through actual internal doors on shared room boundaries. Tests reject unreachable rooms and invalid entry roots. The upper-floor root must be a stair hall.
- The 20-case model evaluator now records per-floor circulation and checks every duplex staircase's adjacent source/upper level IDs, positive clear-width/tread/landing dimensions, containment within both floor plates, and containment inside the upper stair hall. Synthetic tests and the planning-supervision CI suite passed at [53148630913](https://github.com/28royalpapi/Next3D/actions/runs/53148630913) (head `e964aadd`); the 20 actual model-generated cases have not yet returned a receipt.
- Native connector workflow [53148031510](https://github.com/28royalpapi/Next3D/actions/runs/53148031510) passed on PR head `155eea2d`: Windows standalone desktop/shared gateway build, local MCP server and stdio tool discovery, AutoCAD 2027 adapter compilation, Revit 2021–2027 adapter compilation, typed handoff tests and FreeCAD syntax/contract checks. This is automated build/contract evidence, not installed-host GUI execution or save/close/reopen acceptance.
- Current Qwen image/brief run [53147878795](https://github.com/28royalpapi/Next3D/actions/runs/53147878795), on head `4a973c56`, passed pinned runtime installation, exact Phase 2 adapter recovery, real image-conditioned forward/backward smoke and evaluator compilation. The actual 20-case brief-to-plan inference is still running; clarification and INT4 quantize/reload/image tests have not run yet.

### Important honesty boundary in architectural perception

- The current six-class segmenter predicts wall, room-region, door, window, staircase-area and balcony pixels. It does not yet infer room names, room connectivity, native host-wall identity, floor identity or inter-storey stair connections.
- The held-out topology report previously exposed source-sidecar floor/elevation metadata under a label that could be mistaken for model inference. This has been changed to `source_level_metadata_audit`, and receipts explicitly record `model_level_binding_inferred=false` and `model_inter_storey_stair_connection_inferred=false`. The held-out evaluator records its scope as predicted single-plan semantic components/boundaries plus a source-sidecar metadata audit only.
- Opening-to-wall proximity remains a candidate or uncertain result; the source does not provide authoritative opening-to-host-wall IDs. Staircase masks are area-only and do not supply flights, treads, risers, landings, headroom or cross-floor stair geometry.
- Model-facing images are generated monochrome CAD-style drawings rendered from source WKT geometry, not original architect-authored scans. The source corpus is predominantly Swiss residential multi-unit plans; general architectural coverage remains limited.

### Gate states at this checkpoint

- G1 dataset acquisition/admission: **IN_PROGRESS** — generated inputs and masks exist in the workflow, but no completed immutable ZIP and independent clean-extraction receipt.
- G2 semantic understanding: **IN_PROGRESS** — training/held-out metrics pending; level association and stair-flight/transition inference are explicitly not implemented by the current six-class model.
- G3 written brief to plan: **IN_PROGRESS** — stricter validators and CI pass; 20 actual model cases and clarification receipts pending.
- G4 vision compatibility: **IN_PROGRESS** — image-conditioned smoke passed; quantized save/reload/image test and measured package size pending.
- G14 execution schedule: **COMPLETE**.
- Kaggle training remains **not submitted**. Do not push a training kernel until the corpus, vision compatibility and corresponding no-submit preflight all pass.
- Four-host native operation, correction, full four-host acceptance and raster-to-vector reconstruction remain frozen as agreed. Do not infer live host acceptance from the build passes above.

### Immediate next verification

Poll corpus release [53148814386](https://github.com/28royalpapi/Next3D/actions/runs/53148814386), perception-training run [53144922605](https://github.com/28royalpapi/Next3D/actions/runs/53144922605), and Qwen run [53147878795](https://github.com/28royalpapi/Next3D/actions/runs/53147878795). Download and inspect the produced artifacts/receipts; do not mark G1–G4 complete from queued, in-progress or green workflow status alone.


## Addendum — 1 January 2027, architecture perception calibration and staircase-source alignment

This addendum records the current live state of PR #25 after the staircase diagnostics and source-pipeline correction. Re-fetch PR #25 and Actions before relying on any pending status.

### Current branch and commits

- Repository: `28royalpapi/Next3D`
- PR: #25, open and draft; do not merge or mark ready.
- Branch: `nextai-phase3-action-planning-20261228`
- Code head before this handoff update: `e021ff7bab7329277283a3fb3d4de6414e86cd86`
- The handoff update itself is documentation-only and will create a new head SHA.
- Commits made in this work session:
  - `137a17daadd50c9f75da0093549a7f6864fd04ed` — add original-resolution validation calibration regression test.
  - `a2c756fba6bf94c3c7932a67a0fa9aacf5d580c3` — add the calibration test before the expensive perception training step.
  - `a592780e93da82b7cdad41fb451766f95f89c68a` — fix validation calibration to compare 512×512 model probabilities against the original 512×512 validation mask files, not the 384×384 resized training tensors.
  - `272567a3506e318fd5d6117ce281f48018431259` — add shared, validated staircase geometry source selection.
  - `91e09ef84d9a1646eef3cc867011147e11fb2e51` — make semantic mask generation use the shared deduplicated staircase source list.
  - `dcc0e77f3bd92e9273bf95a7eb1dcd784d84f714` — renderer v3 draws explicit stair areas and room polygons labelled stairs/staircase as equivalent area outlines, without text labels, treads or direction arrows.
  - `e566d7bff82bccd48a1df92b85d37f21e6a08cd6` — require renderer v3 in perception data collection.
  - `476d435bd4814174df2d949b6a396c577711d9e6` — require renderer v3 and assert per-plan staircase source counts in the acquisition workflow.
  - `7e85adc6c3e6e25082892df936fae864a9bc8ff5` — add staircase renderer/mask alignment regression tests.
  - `5d415b7c167f944a4a8e7d42730ce20b1169e1b8` — make the semantic mask builder fail closed unless it receives the aligned renderer v3 source policy; record the policy in its manifest.
  - `82f86e6ed69051920357ace15065ed2c9bced010` — make perception training verify the aligned staircase source policy.
  - `e021ff7bab7329277283a3fb3d4de6414e86cd86` — run architecture alignment/calibration tests and enforce the renderer v3 contract in the workflow.

### Verified staircase diagnostics from the released 750-building package

The accepted source package remains the 750-building corpus from immutable source revision `fcf10091b7f8133a984cd5eb7778d48579f87673`, with 600/75/75 building-level train/validation/test separation. The complete release and clean-extraction artifacts are run `53148814386`, artifacts `18405227632` (complete release) and `18404693765` (release audit).

A direct audit of the source records, rendered-drawing manifest and semantic-mask manifest found:

- Staircase pixels account for approximately 1.34% of training-mask pixels.
- 218/1,234 training plans have no staircase-area label; 18/149 validation plans and 19/142 held-out test plans have no staircase-area label.
- 226 training, 28 validation and 18 held-out test plans contain staircase polygons only in the room collection with a stairs/staircase label.
- Renderer v2 emitted only explicit `stair_areas` outlines, while the semantic-mask builder also included room-labelled staircase polygons. Those room-label-only staircase targets were therefore not visibly represented as staircase-area outlines in the corresponding model inputs.
- No topologically equal or intersecting duplicates were found between explicit stair-area geometry and room-labelled stair geometry in the pinned source package.

The old six-epoch, 1.94M-parameter U-Net checkpoint remains a failed baseline for the staircase threshold, not the final model:
- wall Dice 0.897 (minimum 0.60)
- room Dice 0.942 (minimum 0.60)
- door Dice 0.597 (minimum 0.45)
- window Dice 0.789 (minimum 0.45)
- staircase-area Dice 0.315 (minimum 0.40)
- balcony Dice 0.562 (minimum 0.45)

Held-out component analysis found staircase recall was weak and predictions more fragmented than reference regions. The next run must retain all six existing class thresholds and the untouched 75-building test split. It must not use test data for training, epoch selection or threshold calibration.

### Fixes now in source; CI/training result still pending

- `calibrate_decision_thresholds` now loads the exact hash-verified original 512×512 validation sidecar masks. The prior code compared 512×512 probabilities with 384×384 target tensors and would fail at boolean indexing. A deterministic regression test was added.
- New `architecture_staircase_geometry.py` is the shared staircase source selector for renderer and mask builder. It validates WKT, removes topologically duplicate polygons, and returns explicit and room-labelled staircase geometry with source attribution.
- Renderer v3 draws both source forms with the same outline method and records counts by source. It does not add staircase labels, treads or UP direction.
- The mask builder and trainer reject mismatched source-policy/renderer versions.
- The acquisition workflow now runs all `test_architecture_*.py` tests, compiles the shared helper, and asserts the renderer v3 manifest policy before training.

No CI test result for these latest changes is yet accepted. The new 750-building acquisition/perception run is `53156220755` on code head `e021ff7bab7329277283a3fb3d4de6414e86cd86`; it was pending at the last check and had not yet created a job or artifacts. Re-query its job and artifact status. Do not claim a new checkpoint or staircase pass until its clean acquisition, alignment tests, training, six unchanged test Dice thresholds and 142-plan/75-building topology evaluation complete.

### Written brief-to-plan and model compatibility

- The earlier Qwen workflow attempt `53147878795` passed pinned runtime install, adapter recovery, image-conditioned CPU forward/backward smoke and code compilation, but was cancelled during the 20-case actual brief-to-plan step. Clarification and INT4 quantize/save/reload steps did not run in that attempt.
- The cancelled job was restarted. The latest observed job was `164603248798`, running the actual 20-case evaluation step. Its image-conditioned model smoke and compilation steps completed; clarification and INT4 are still pending until the 20-case step completes.
- This runtime uses the hash-pinned Qwen3.5-0.8B base and recovered Phase 2 adapter. Previous logs recorded approximately 4.3 GiB peak RSS and PyTorch reference-kernel fallbacks on CPU. Each actual brief is generated with the production prompt/native tool schema and up to 6,144 new tokens; the runner validates complete brief extraction, native floor-plan contract, dimensions, room arrangement, stairwell/levels, layout diversity and SVG artifact integrity.
- Do not treat the image-conditioned zero-optimizer smoke as the 20-case planning acceptance. Do not treat a successful workflow process as a Requirement 6 pass unless the artifact receipt reports 20/20 accepted cases, 10 single-storey and 10 two-storey cases, valid SVG outputs and the clarification acceptance receipt passes.
- Requirement 10 remains in progress until actual INT4 quantization, package measurement, save/reload and fresh image-conditioned inference complete. The full model + processor + tokenizer + adapter package must be measured against the unchanged 800 MiB target.

### Requirement state and release boundaries

- Requirement 3: accepted PASS on the 750-building dataset package and clean-extraction audit.
- Requirement 4: IN_PROGRESS; old model has five class passes and staircase-area Dice below 0.40. The v3 data alignment and calibration fixes are awaiting the next training result.
- Requirement 6: IN_PROGRESS; actual model 20-case and clarification receipts remain outstanding.
- Requirement 10: IN_PROGRESS; image-conditioned CPU smoke is proven, INT4 package/save/reload/inference measurement remains outstanding.
- Requirement 11: NOT_STARTED as a complete immutable, human-reviewed, paired-host architectural operator training corpus. It is not the same dataset as the 750-building perception package.
- Requirement 14: COMPLETE; the versioned full execution schedule remains the source of truth.
- No Phase 3 Kaggle training submission has been made. Do not submit until Requirements 2/4/6/10 and the full Requirement 11 corpus gate pass, then re-run the no-submission preflight and require `training_submission_allowed=true`.


### Follow-up — helper hash pinning and workflow-order correction

After the previous addendum, the source-alignment implementation received these additional commits:

- `31056b462383d74e0fbed49e35034bbd5f4c9281` — record the shared staircase geometry helper SHA-256 in the renderer manifest.
- `3162cf4d4e7a95176585b409b9ff6b3b42b40855` — bind the semantic-mask manifest to that exact helper hash.
- `45317da226be7e0762088737fe976792e49103f9` — verify the shared helper hash before training and require the mask manifest to match it.
- `3b918a795bf76aca141fa2b670ac9ce161796e68` — assert the source/helper hashes in the workflow.
- `f665e7c17166d6fc79e6b235e348da03f8343ffe` — fix the workflow's drawing-root assignment order before it reads the drawing manifest in the mask-verification step.

The renderer source, shared helper, mask manifest and training reader are now linked by SHA-256 checks. The mask builder fails closed unless the drawing manifest carries the expected v3 policy; the trainer independently recomputes the helper hash and checks both manifests.

At the last check, PR #25 remained open/draft at branch head `f665e7c17166d6fc79e6b235e348da03f8343ffe`. The new 750-building acquisition/perception workflow is run `53156514579` (pending, no job assigned yet). Re-query before claiming the regression tests, re-render, mask build, retraining or held-out test have run.

The restarted Qwen workflow `53147878795`, job `164603248798`, remains in its actual 20-case brief-to-plan step. The image-conditioned CPU smoke and source compilation steps completed; actual-model clarification and INT4 quantization/save/reload/image-test steps are still pending behind that generation step. Do not describe Requirement 6 or Requirement 10 as passed yet.


### Follow-up — 1 January 2027: measured CPU INT4 package and separate compatibility contract

This section supersedes stale assumptions in earlier same-day notes about the INT4 implementation. Re-check the active GitHub Actions runs before relying on pending statuses.

#### CPU INT4 package measurement

Diagnostic artifact `18409443866` from workflow run `53159270337` was downloaded and inspected directly. The receipt reports:

- Pinned base: `Qwen/Qwen3.5-0.8B`, revision `2fc06364715b967f1860aea9cf38778875588b17`.
- Recovered Phase 2 adapter file hashes verified.
- CPU runtime: Python 3.12.16, Torch 2.9.1+cpu, TorchAO 0.17.0.
- 237 linear layers converted to CPU A16W4 INT4 `Int4OpaqueTensor`, tinygemm, group size 128.
- Two large embedding modules converted to per-row INT8: `model.visual.pos_embed` and `model.language_model.embed_tokens`.
- Zero remaining unconverted linear modules.
- State dictionary: 713,700,717 bytes.
- Complete model package: **733,711,783 bytes (699.722 MiB)**.
- Unchanged ceiling: 838,860,800 bytes (800 MiB). The measured package is below the ceiling by 105,149,017 bytes.

The receipt status remains `NOT_YET_PASSED`, not `PASS`. The quantization, package-size, strict state-dictionary reload, processor reload, finite image tensor and image-token-presence subchecks passed. The final image-generation response was truncated at 96 new tokens, so its JSON was incomplete. The INT4 generation limit was increased to 768 tokens and the new run must repeat the full save/reload/image inference and exact package inventory checks. The 800 MiB ceiling has not been changed.

#### Image compatibility scope versus semantic accuracy

Do not use the Qwen compatibility smoke to claim semantic understanding. Requirement 10 checks that the pinned multimodal model and recovered adapter accept the real image tensor, visual and language LoRA paths produce finite gradients, a complete structured `language/trace` response is generated, and the serialized package can be reconstructed and used for image inference. The response's mentions of walls, rooms, doors, windows, stairs and dimensions are diagnostic only. The receipt explicitly sets `is_architectural_semantic_accuracy_proof=false`.

Requirement 4 is the separate labelled semantic accuracy gate: fixed per-class Dice thresholds on the untouched 75-building test split, including staircase area >=0.40. Keep those gates separate.

The shared `architecture_vision_output.py` validator now accepts a valid non-empty production `language=nlp`, `trace` response. It does not reject responses merely because an output trace omits a category or lacks numeric dimensions. This avoids turning a compatibility smoke into an invented semantic-accuracy threshold or pressuring the model to hallucinate dimensions. It still rejects truncated/invalid JSON, wrong response schema and empty traces. Diagnostic category-mention flags are recorded but not used as an accuracy gate.

#### Failure receipts and latest tests

Both Qwen and INT4 workflows now upload a small diagnostic JSON artifact separately from large model packages, so failures preserve the exact generated trace, error and measured package fields without requiring download of a hundreds-of-megabytes archive.

The original INT4 attempt at 96 tokens is diagnostic only:
- Run `53159270337`, job `164615882845`, artifact `18409443866`.
- Package size subgate passed at 733,711,783 bytes.
- Strict state reload, processor reload, finite pixel tensor and image-token checks passed.
- Final generation was truncated at 96 tokens; overall status was `NOT_YET_PASSED`.

The next INT4 run uses the 768-token generation limit and the shared structured-output contract. The next Qwen runtime run records explicit compatibility evidence and checks it before starting the 20-case planning evaluation.

#### Brief-to-plan changes

The actual 20-case evaluator now exposes both production architecture tools to the model. The model must select between `queue_architectural_floor_plan` and `queue_multistorey_building`; the intake validator checks the choice against the confirmed storey count. Acceptance requires 20/20 successful cases, 10 single-storey detached homes and 10 two-storey duplexes, valid plan/geometry checks, layout diversity, and all 30 floor SVG files with hashes. The missing/contradictory brief clarification tests remain a separate required step. An image smoke pass is not a Requirement 6 pass.

#### Latest execution state at the time of this note

- PR #25 remains open/draft; do not merge or mark ready.
- Branch `nextai-phase3-action-planning-20261228`.
- Latest known HEAD before this documentation commit: `9186a2b40b411e9e18796475b39c864605cfcf70`.
- Requirement 3 remains accepted PASS on the aligned 750-building package; Requirement 14 remains COMPLETE.
- Requirement 4: renderer/mask v3 and original-resolution validation calibration tests passed; the new U-Net training/evaluation job `53156514579`, job `164607652840`, was still running its six-class training step. No new Dice result or replacement checkpoint has been accepted.
- Requirement 6: the current Qwen runtime job `53159728398`, job `164617312815`, was installing its pinned multimodal runtime. Earlier attempts failed at the initial image smoke under the superseded output contract; no 20/20 actual-model plan receipt has passed yet.
- Requirement 10: measured package-size subgate is now below 800 MiB, but the 768-token full post-reload image-generation step is pending. Do not mark complete until a final receipt has status `PASS`.
- Requirement 11 remains blocked by dependent operator planning/native-execution gates. Do not create it from unpaired synthetic examples or the perception image corpus.

No Kaggle training submission has been made. Preserve the no-submission guard until all prerequisite phase gates and the separate immutable operator-training corpus have passed.


## Addendum — 1 January 2027 — model-agnostic architectural governance workstream

This addendum supersedes the earlier handoff sections wherever they direct the immediate work back to Kaggle training or Windows packaging. Those assets and workstreams are preserved, but the user's current priority is the architectural engineering system.

### Controlling product direction

- The current implementation priority is architectural governance/rulebooks, building typologies and occupancy, a universal host-independent building model, a deterministic spatial/geometry planning engine, live project editing, and later verified CAD/BIM interoperability.
- The LLM is a replaceable reasoning and interaction layer. It is not the authority for dimensions, regulatory values, geometry validity, fire/accessibility compliance, or proof of native execution.
- Architectural hard constraints are non-compensatory. Code rules must be tied to project jurisdiction, authority, edition, amendments, applicability and source evidence. Missing facts remain unresolved; no universal numeric code values may be invented.
- The architectural model must ultimately support irregular polygons and curves, non-orthogonal grids, multiple coordinate frames, split levels, large sites, multiple buildings, specialist occupancy, complex circulation and large architectural forms.
- Structural design is deferred until the architectural foundation is established. Preserve existing structural contracts but do not expand structural work in this workstream.
- Do not submit Kaggle training, spend GPU quota, expand model training or make Windows installer/packaging the immediate task unless the user explicitly reopens that priority. Preserve the existing notebooks, model, datasets, Windows workspace and native connectors.

### Repository implementation added

The following files were added to branch `nextai-phase3-action-planning-20261228`:

| File | Purpose |
|---|---|
| `docs/next-ai/ARCHITECTURAL_GOVERNANCE_AND_RULEBOOK_FRAMEWORK.v1.md` | System authority, responsibilities, design lifecycle, 24 rulebook families, building type library, geometry, optimisation, safety, rule governance, editing, interchange and acceptance requirements. |
| `schemas/nextai-architectural-rule.v1.schema.json` | Draft 2020-12 schema for source-bound, applicability-aware, testable architectural rules. |
| `architecture/rulebooks/registry.v1.json` | 24 architectural rulebook modules with responsibilities, existing repository foundations and honest implementation status. |
| `architecture/building-types/catalogue.v1.json` | 25 initial building-type families with specialist requirements and explicit not-yet-implemented status. |
| `architecture/rulebooks/core-invariants.v1.json` | 20 initial model/design invariants, each represented as a draft conforming to the new individual-rule schema. |
| `tests/nextai/test_architectural_rulebooks.py` | Schema, rule conformance, module identity, typology and governance regression tests. |
| `.github/workflows/nextai-architectural-rulebook-validation.yml` | Dedicated CI validation for the rulebook assets. |
| `AGENTS.md` | Added the controlling architectural-first priority and explicit pause of immediate Kaggle/Windows packaging work. |

### Evidence

- Core documentation/schema/catalogue/rule definitions and CI were committed on the active PR branch. The initial compact invariant records were then expanded into full individual-rule-schema records.
- Dedicated workflow [53167792015](https://github.com/28royalpapi/Next3D/actions/runs/53167792015) completed **SUCCESS** on source commit `b31a1229d14b874a76f18e8aa71ed51989385b7e`. Its steps installed the pinned JSON Schema validator and ran the architectural rulebook contract tests successfully.
- The test suite checks Draft 2020-12 schema validity, conformance of all 20 core rules, unique rule IDs, registration against all 24 rulebooks, all 25 typology IDs and draft/non-active lifecycle safeguards.
- This is schema/registry governance CI. It is not yet proof that all 24 rulebooks are populated, that legal/code clauses have been independently verified, that a complete architectural solver exists, or that native CAD/BIM interoperability has passed.

### Important current status

- 24 rulebook families are catalogued; complete population remains outstanding.
- 20 core invariant definitions exist; all are deliberately `draft` and `not_reviewed`. Partial existing code references do not activate a rule.
- 25 building typologies are catalogued; all are explicitly marked as not yet implemented as complete specialist packs.
- The new CI contract passes on the documented source commit.
- No new native-host desktop acceptance was performed in this workstream.
- No Kaggle submission or GPU training was performed.
- No Windows packaging work was performed.
- No universal IFC/DWG/DXF product or lossless round-trip capability is claimed.

### Next implementation priorities

1. Complete formal rulebook authoring and review for AR-01 through AR-24, starting with project basis, jurisdiction/source governance, site planning, spatial quality, geometry, grids, openings, circulation, accessibility and fire/life safety.
2. Establish official-source acquisition and review for the initial jurisdictions, with exact clauses, editions, amendment status and applicability. Do not populate unverified numeric values.
3. Design the next version of the shared building model for arbitrary polygon/curve geometry, topology, coordinate frames, multiple buildings, levels, semantic object identity and large-site scale. Do not carry forward rectangular room-only assumptions as universal.
4. Implement geometric and spatial solver interfaces and non-compensatory validation gates.
5. Add blind test projects for irregular geometry, high-complexity circulation, mixed-use and specialist occupancies before claiming architectural quality.
6. Only after the model/rules foundation is stable, resume the live workspace, native-host and CAD/BIM exchange acceptance work.

At the start of the next session, fetch the live PR #25 head and exact-head Actions status. The earlier handoff is historical; this addendum records the current architectural-first product direction and its evidence boundary.
