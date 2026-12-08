# Single Brain implementation ledger

Branch: `feat/single-brain-core`. Specification: PODA Single Brain implementation specification supplied by the owner. This ledger describes delivered source, not a declaration of completed architecture. Main is unchanged.

## Verified implementation history

| Commit | Evidence |
|---|---|
| 25b0ad7 | Atomic message experience lineage, archive transfer before ordinary-chat pruning, chronological timeline and deletion tombstones. |
| 782df5a | Incorporated PR #49's native-context changes, repaired research test mocks and enabled comprehensive regression discovery. |
| 63df0dc | Structured pre-routing context, temporal recall, PageRank, receipt references, request traces. |
| 73df699 | Persistent goals, checkpoints and timeline/objective UI. |
| f5d9621 | Reviewed local procedural learning, Sleep job tracking, association edit revisions and rollback. |
| 449c0a1 | Fixed PR #49 application matcher regressions and stale test fixtures. |
| ffb343a | Actual GGUF inspection and gated local llama.cpp LoRA execution; no trained adapter artifact claimed. |
| 8749c9a | Request-local episodic semantic seeds and direct encrypted pre-migration snapshot. |

## Architecture and dependencies

The SQLCipher database continues to own the state. `messages` is the live transcript, and `brain_events` is chronological identity and post-compaction storage. `memory_nodes`, `memory_links`, existing embeddings, proposal and receipt tables are retained authoritative data, not copied into an independent second graph. `brain_experience_view`, `brain_node_view`, `brain_edge_view` and FTS indexes are projections. The context engine consumes these records. The existing semantic ranker remains a compatibility provider, not yet fully replaced. No new learning record confers tool permission.

| Existing dependency | Integration | Outstanding work |
|---|---|---|
| memory/store.py; chat/working_context.py; runtime/db.py | Insertion triggers, archive-before-delete transaction, backfill, live/archived chronological reads | Message edits and all import/branch provenance, complete deletion audit |
| memory/retrieval.py; chat/prompt.py; chat/router.py | Resolver-controlled semantic recall, event-derived ranking factor, PageRank over committed links, traces, planner and answer evidence | Move all semantic candidate generation into one traversal; no redundant prompt excerpts; local classifier; every direct API path |
| memory/router.py; memory/layout.py; memory/surface.py; memory/embedding_jobs.py; memory/summaries.py | Preserved canonical semantic storage, geometry and editing; added revisioned association edits | Replace rigid hierarchy with dynamic overlapping semantic regions; atomic event embeddings; full region UI |
| memory/knowledge.py; memory/knowledge_router.py; memory/hindsight_bridge.py; memory/hindsight_runtime.py | Existing compatibility knowledge and feedback remain available | Consolidate entity identity, factual validity, Hindsight projection/deletion; remove competing independent semantic policies |
| agent/orchestrator.py; agent/receipts.py; agent/native_workflow.py; agent/native_routing.py | Objective checkpoint and verified receipt links; conservative same-session continuation, PR49 fixes; route context before plugin/folder selection | Universal action/observation experience stream, structured cross-stream and multi-objective plans, verified completion state machine |
| agent/tools.py; connectors/messaging/remote.py; daily_updates/service.py | Existing tool permission model retained; scheduled run_chat uses scoped resolver (no unsolicited personal history) | Direct memory tools and remote command planner still bypass shared per-request semantic resolution; voice/direct connector coverage audit |
| imports/profile.py; imports/service.py; runtime/skill_library.py; runtime/skill_evaluation.py | Existing profile and skill providers retained | Integrate provenance and reviewed procedures in one learning policy; historical source gaps explicitly unknown |
| brain/learning.py; brain/associations.py | Bounded opt-in local Sleep, explicit-user lesson review, supersession/retirement, committed weight changes/rollback | Outcome-based learned procedures, unattended consolidation tests, conflict resolution, consolidation of factual/semantic regions |
| brain/neural.py; runtime/inference.py; tools/brain_tensor_experiment.py | Encrypted adapter registry, model fingerprint, actual runtime LoRA loading/scale verification, isolated worker, real baseline vs adapter code, explicit reviewed deployment/retirement; offline numeric F32/F16 checkpoint copy | Real model training, validated actual neural evaluation, activation interventions, semantic-to-weight mapping, fully integrated parameter-edit UI and revisioned checkpoint deployment |
| brain/router.py; static/brain.js; static/memory.html; static/app.js; chat/diagnostics.py | Timeline, Objectives, Learning, Neural, association edits and cognition trace | Full unified dynamic graph visualization, graph traversal trace details, inspectable receipt/system event timeline; accessibility/live UI exercise |
| security/router.py; security/crypto.py; runtime/db.py | Existing authorization unchanged; direct SQLCipher pre-migration snapshot added, encrypted DB startup and regression suite | Normal V1 backup/restore still uses legacy plaintext temporary path; verify all retention, derivative and adapter deletion, crash residue cleanup; do not claim full privacy acceptance |

## Migration and rollback

Schema changes are additive. Existing user data is not replaced or cleared. In encrypted profiles with existing messages and any missing Brain schema marker, startup exports an encrypted snapshot using the same local key, validates integrity and table presence, then runs schema migration inside a transaction. Snapshot filename starts with `pre-single-brain-` in the configured backup directory. The prior app is not switched automatically. For offline recovery, stop PODA and preserve the current database and associated WAL/SHM files separately before any replacement; restore the encrypted snapshot with the original key, and use the prior app build. Restoring a snapshot discards later writes; export those separately first. Do not delete the OS key. This is a same-profile recovery artifact, not the portable backup format. No automatic restoration tested. Pre-existing missing historical message bodies/timestamps cannot be fabricated.

## Test evidence

- Baseline failure: workflow run 47982949601, stale native research fixture; 124 passed / 1 failed / 1 skipped.
- Run 47984926666 (73df699): Swift build, signed app launch passed; 437 Python passed / 25 failed / 16 skipped. Regression fixes committed in 449c0a1.
- Run 47986401582 (ffb343a): Swift, signing, launch passed; 461 Python passed / 16 skipped, eight subtests passed, 118.94 seconds, zero Python failures. Full job failed because JS test environment lacked jsdom. Source preflight 22 Brain / 10 native-routing tests passed.
- Run 47987110920 (8749c9a): source preflight 23 Brain / 10 native-routing tests passed. Packaged regression and real SQLCipher snapshot test were still running when checked.
- Current CI installs a pinned test-only jsdom version and executes all JS tests. See Actions for exact latest status; no future result is assumed.

Unit tests cover chronology, idempotent archive, deletion/index, scoped date retrieval/DST, objective lifecycle and cautious resumption, numerical association influence, procedure review, GGUF inspection, actual F32/F16 fixture parameter change, per-request semantic evidence/reset, and migration snapshots. Synthetic numerical fixture tests are not actual model-output evaluations. Local model and adapter availability is not established on CI. Baseline same-model accuracy, continuation success, wrong-target/duplicate-action rate, latency, token use, resource use and neural quality have not been measured against a paired workload. A successful compile or Python suite is not proof of all specification acceptance criteria.

## Neural experiments

Use the local Neural view to inspect a supported single-file text GGUF and obtain its SHA-256. Register a compatible local LoRA adapter linked to an approved procedure, compare baseline vs adapted output, and review before deployment. Actual registered adapters load with llama.cpp, not a simulation. Successful output difference is necessary but not sufficient to establish quality. The private temporary worker file is removed after loading verification; crash residue remains an open concern.

Offline, `python tools/brain_tensor_experiment.py SOURCE.gguf NEW.gguf --tensor NAME --index N --delta VALUE --base-sha256 SHA --confirm-new-checkpoint` edits a single actual F32/F16 parameter in a separate new checkpoint and reports both hashes and exact before/after values. The original must remain unchanged. Quantized parameters, automatic activation, and claims of interpretable semantic effects are unsupported. Compare outputs separately with the original model; discard the copy to roll back. This command is an experiment, not continual training or a privacy-preserving trained adapter.

## Release gate

Do not merge or label this architecture complete based solely on this ledger. Complete the outstanding work, pass the full current CI, run paired local model benchmarks and hardware acceptance on the target Mac, verify existing encrypted profiles and recovery, and obtain explicit user approval before activating any experimental model adaptation.
