# Kaggle native operator evidence audit request

Requested at: 2026-12-17

Purpose: run the read-only audit for the private Kaggle dataset `habeeblateef/nextai-native-operator-traces`.

This audit must verify the real file manifest, SHA-256 artifact paths, four-host version declarations, distinct workspace observations, tool-use episodes, native execution traces, and save/close/reopen receipts against the committed Autodesk-first training profile.

**Safety:** this request authorizes the read-only evidence audit only. It does not authorize a GPU training submission. The final operator-training workflow must remain blocked until the audit passes and the parent checkpoint lineage is independently confirmed.
