# Single Brain implementation ledger — architectural integration pass

Branch: feat/single-brain-core. Audited starting commit: a4da98ff4b7b8cc9d842b8d9bec45c9bb6b1f49e. Implementation revision documented here: 8bbaa99351c72a8c752447f7c523985bf561357f. The original owner-supplied PODA_Single_Brain_Implementation_Spec.md remains authoritative. This is a partial integration release, not an assertion that every acceptance criterion has passed. Main is unchanged.

## Integration commits

| Commit | Delivered |
|---|---|
| bfc3582 | Structured context contract and receipt-backed objective progress; native playhead and window checks. |
| 70adbd4 | Incremental encrypted event-vector candidate index and exact reranking; resolution finalization fix. |
| 31a616b | Bounded typed associative traversal, inhibition, indirect evidence, retired-source suppression; Hindsight SDK compatibility correction. |
| 76c5185 | Real runtime paired adapter quality suite, role-specific gates, held-out target/control scoring, previous deployment quarantine. |
| 1904521 | Idle-aware unified maintenance scheduling and reviewed verified-workflow candidates. |
| 50a3438 | Shared bounded history pack, source deduplication, temporal ranges and preceding-event reference support. |
| 20514a9 | Resolve before resuming; fresh native observation from recorded identity rather than replaying historical tickets. |
| a7bb849 | Canonical source graph overlay in main 3D view, inspectable evidence, inferred objective/subject/time boundaries. |
| fdb0c76 | Receipt deletion retirement guard, classifier resumption safety, test fixture transaction correction. |
| 8bbaa99 | Paired retrieval benchmark and CI smoke benchmark. |

## Requirement-by-requirement ledger

Source paths below are relative to poda_app unless marked otherwise. Schema additions use existing database initialization and encrypted profile migration rather than a separate authoritative memory database. UI integration is distinguished from backend APIs.

| Requirement | Source and runtime integration | UI and persistence | Evidence and outstanding work |
|---|---|---|---|
| 1. Context Intelligence authority | brain/context.py, contract.py, classifier.py, cognition.py, chat/router.py, agent/orchestrator.py, agent/native_routing.py, agent/native_workflow.py. Structured operation, validated references, evidence, temporal/permission constraints, resolution trace; consumed by normal chat, objective selection and native lookup. | Chat cognition trace; references derived from canonical records; additive database migrations. | Classification/context/refresh/routing unit tests. Partial: legacy direct tools, voice, remote, plugin, scheduler and connector paths not universally consolidated; some downstream interpretation remains; no complete real-model reference accuracy suite. |
| 2. Objective lifecycle | brain/objectives.py, progress.py, operations.py and receipt/native/chat paths; persisted steps, observed/verified progress, conservative refresh, automatic completion for supported verification criteria. | Objective inspector with steps and verification; persistent objective/receipt references. | Objective/progress/refresh tests. Partial: no general subgoal/dependency execution scheduler, full lifecycle intent coverage, multi-objective conflict manager or generic final-state verifier. Cross-chat uncertain native path starts fresh read-only inspection, not automatic continuation of all pending mutations. Closed targets may require explicit opening. |
| 3. Typed retrieval | brain/associative.py, retrieval.py, vector_index.py, graph.py, regions.py, context.py, associations.py; bounded typed traversal and inhibition; legacy retrieval consumes graph signals. | Source graph, association editor and cognition trace; persisted event embeddings/index and association revisions. | Context/index/region/learning tests; synthetic 100k benchmark below. Partial: legacy memory candidate loading and some surface/embedding work still scan broadly; not every typed entity is an independent primary seed; complete correction validity and verified-use reinforcement remain open. |
| 4. Episodes and temporal reasoning | brain/experiences.py, lineage.py, context.py, objectives.py; chronological event identities independent of inferred objective/subject/gap boundaries; ISO ranges, relative weeks, uniquely identifiable preceding-event anchor. | Timeline, episode API, chronology overlay; retained event records. | Experience/episodes/context tests. Partial: segmentation is a bounded recent-event heuristic, not comprehensive cross-stream episodic reasoning; full edit/regenerate/fork ancestry, temporal validity and arbitrary natural-language dates remain open. Never fabricate absent historical events. |
| 5. Cognitive authority migration | brain/consolidation.py and chat/router.py unify bounded maintenance scheduling with Brain Sleep; compatibility providers retained (see below). | Existing memory/Brain interfaces preserved; jobs and evidence retained. | Consolidation and prior full CI. Partial: independent legacy skill, profile, knowledge, Hindsight and direct retrieval policies are not all eliminated. |
| 6. Central 3D explorer | brain/topology.py, graph.py, static/memory.js, static/brain.js, static/memory.html, brain/router.py; actual bounded canonical graph overlay with separate chronological links and source inspection. | Main memory scene overlay toggle, source navigation, preserved existing edit/commit/discard workflow. | JS syntax/preflight; earlier full JS suite predates overlay. Partial: cosmetic source positioning is not a weight edit; existing explicit association/geometry editing remains distinct. Full typed episode/subgoal/behavior/parameter coverage, layout scalability and live interaction acceptance remain open. |
| 7. Sleep and learning | brain/learning.py, consolidation.py, privacy.py, chat/router.py; explicit reviewed lessons plus verified supported workflow candidates, idle-aware scheduling and source-linked retirement. | Learning review, source receipts, persisted jobs/candidates. | Consolidation deletion regression corrected in fdb0c76; preflight passed. Partial: general procedure extraction, failure mode learning, evidence-based reinforcement and controlled automatic training not complete. |
| 8. Neural adaptation and behavior | brain/neural.py, adapter_quality.py, runtime/inference.py; real LoRA runtime path, model fingerprint, isolation, reviewed paired exact-match target/control quality gate for communication, reasoning and coding response roles. | Neural quality UI, role suites and deployment/retirement persistence. | Quality tests and full CI 76c5185. No real artifact quality run on target model. Planning, context-classifier, visual and native-action adaptation not enabled; no unsupported role deployment, no change to authorization. Unified personality/behavior state and validated adapter combinations remain open. |
| 9. Training and neural experiments | brain/training.py, training_worker.py, features.py, feature_worker.py, patches.py, neural.py, adapter_quality.py; preserved real limited local optimization, activation intervention and numeric checkpoint experiment code. | Existing training/feature/Neural APIs and experimental controls; quality gate supersedes output-difference-only deployment. | Synthetic training/neural/quality tests; actual trained GGUF conversion, tokenizer identity, held-out role improvement, MLX expansion, sparse feature discovery and real-Mac rollback not demonstrated. Supported features remain capability-gated. |
| 10. Budget and scale | brain/context.py, vector_index.py, retrieval.py, chat/router.py, chat/prompt.py; one bounded normal-chat history pack, source deduplication and existing context-overflow recovery; approximate bucket index with exact rerank. | Context trace includes character budget, evidence counts and omissions; index persists with event vectors. | Context-budget/index tests and benchmark below. Partial: character estimates are not exact tokenizer budgets; legacy callers and bulk memory embeddings still need consolidation; no real model token/peak RAM/UI stress measurements. |
| 11. Privacy | brain/privacy.py, experiences.py, learning.py, consolidation.py, neural.py, runtime/db.py and security/crypto.py; preserve encryption and authorization, additive encrypted snapshot migration, deletion-linked index/lesson retirement. | Existing deletion and retirement UI; no transfer of expired native tickets. | Encrypted migration tests in full CI; source-retirement regression fixed. Partial: every derivative, imported fact, diagnostic, temporary file and backup/crash path not exhaustively audited; normal portable backup/restore privacy path and target-profile recovery not fully validated. No promise of arbitrary neural unlearning. |
| 12. Verification | .github/workflows/desktop.yml, tests/test_brain*_unit.py, tests/test_brain_encrypted_migration.py and existing regression suite; tools/brain_retrieval_benchmark.py. | CI logs and local benchmark reproducibility. | Last full green verified below. Later corrected preflight passed; latest full build not confirmed at report time. No real VirtualDJ/Electron interactive Mac run, actual trained adapter improvement, or complete paired action/task accuracy workload. |
| 13. Definition of completion | This ledger tracks implemented source, runtime, UI, migration, tests and limitations. | Branch only; no merge or installation on owner's computer. | Full experience-to-adaptation loop across all domains is not yet proven. Do not describe this as complete or production-ready. |

## Retained dependency map

| Module | Authority and purpose |
|---|---|
| runtime/db.py, brain/experiences.py | Authoritative existing encrypted database, event identity/archive, additive schema and migration. |
| memory/store.py, chat/working_context.py | Canonical legacy records and compatibility context; source-linked, not a new independent database. Some old recall paths remain. |
| memory/retrieval.py, brain/retrieval.py | Compatibility candidate/rank providers; typed graph influence and inhibition integrated, but bulk candidate scans not yet removed. |
| memory/layout.py, memory/router.py, memory/surface.py, memory/embedding_jobs.py, memory/summaries.py | Legacy editable geometry, storage APIs, embedding and summary projections. Maintenance scheduling integrated; not all policy consolidated. |
| memory/knowledge.py, memory/knowledge_router.py | Existing fact/entity persistence and API; typed source references exposed; full validity/correction migration outstanding. |
| memory/hindsight_bridge.py, memory/hindsight_runtime.py | Optional derived semantic provider; Hindsight compatibility verified at earlier revision. Complete deletion and governance audit outstanding. |
| imports/profile.py, imports/service.py | Source/import records, compatibility profile interpretation; provenance gaps preserved. |
| runtime/skill_library.py, runtime/skill_evaluation.py | Existing skill providers remain; shared history pack deduplicates available source-linked evidence, not a full replacement of skill selection. |
| agent/orchestrator.py, agent/receipts.py, agent/native_workflow.py, agent/native_routing.py | Authoritative execution, validated state/receipts, exact target identities and authorization; Brain selects/references but cannot grant access. |
| agent/tools.py, connectors/messaging/remote.py, daily_updates/service.py | Existing authorized direct/remote/scheduled execution; partial resolver integration, no universal migration claim. |
| chat/prompt.py, chat/router.py, chat/diagnostics.py | Current conversation, shared history pack, traces; legacy fallback for unsupported entrypoints. |
| runtime/inference.py, brain/neural.py, training.py, adapter_quality.py | Actual inference and capability-gated adaptation; role approval and quality metadata, not action authority. |
| brain/topology.py, graph.py, static/memory.js, static/brain.js | Derived views, real relationships, editable committed association interface and cosmetic source overlay. |

## Measured behavior

Paired synthetic vector benchmark, run in a Linux x86_64 container with Python 3.13.5, using a fetched copy of the committed vector-index source and equivalent benchmark harness. 64 dimensions, 24 queries per scale, seeded data including four old sources per scale. Prior policy = last 4096 vectors; indexed policy = actual LSH candidate generation, recent-256 fallback, exact cosine rerank. In-memory SQLite, not SQLCipher or production database. These numbers are not a same-LLM or Mac performance benchmark.

| Nodes | Previous top-1 /24 | Indexed top-1 /24 | Previous median/p95 ms | Indexed median/p95 ms | Mean candidates | SQLite page-size estimate MiB | Incremental build s |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | 24 | 24 | 19.444 / 21.802 | 6.256 / 6.634 | 281.7 | 2.09 | 0.224 |
| 10,000 | 11 | 24 | 82.948 / 98.794 | 13.252 / 15.130 | 576.2 | 20.83 | 2.047 |
| 100,000 | 0 | 24 | 84.023 / 92.937 | 46.022 / 49.243 | 1791.2 | 209.37 | 21.597 |

Reproduce: python tools/brain_retrieval_benchmark.py (see --help for options). CI smoke uses 1000 and 10000 nodes, 12 queries. Synthetic source recovery is not factual answer accuracy. Full model-level metrics including temporal correctness, resumption, wrong-target/uncertain-action rate, tokens, peak unified memory, real disk and UI latency remain unmeasured.

## Verified CI at report time

- Run 47990456804 on a4da98ff: 469 Python passed, 16 skipped; Hindsight dependency resolution failure.
- Run 47992731496 on 70adbd4: full successful macOS workflow; 10 native/38 Brain preflight tests; Swift, signed packaging, launch, JS suite, 5 backend tests, 478 Python passed, 16 skipped, 8 subtests; Hindsight 1 passed, 6 deselected.
- Run 47993339899 on 76c5185: full successful macOS workflow; 10 native/39 Brain preflight tests; Swift, signed packaging, launch, JS suite, 5 backend tests, 479 Python passed, 16 skipped, 8 subtests; Hindsight 1 passed, 6 deselected. Last fully verified build when checked.
- Runs 47994580746 and 47995019249: preflight failure on workflow lesson retirement, fixed in fdb0c76.
- Run 47995253740 on fdb0c76: source-preflight passed, 10 native + 73 Brain tests; Apple Silicon job in progress when checked.
- Run 47995394246 on 8bbaa99: pending when checked. No claim of green latest head. See repository Actions for actual subsequent status.

Acceptance status: automated fixtures cover interruption/resumption, supported deterministic completion, indexed older-source recovery, association revisions, bounded context, source retirement, role quality logic, encrypted migration and numerical fixture operations. They do not establish real target-app behavior, arbitrary multi-goal scheduling, fully correct contextual reference resolution after restart, actual training/adapter improvement, or complete privacy. Do not confuse a passing mock, fixture, package or compile test with real execution evidence.

## Decisions and release safeguards

- Preserve existing app storage and permission policies; no historical memory or learned procedure grants access. Cross-chat recovery uses freshly validated read-only discovery, then user-approved mutation where appropriate. No old tickets replayed.
- Approximate locality-sensitive candidate search is selected for bounded retrieval without a new external dependency. Dimensions and quality on real embeddings still need assessment.
- Explicit, exact-match target/control evaluation was selected as the first measurable deployment gate. It is deliberately conservative and not a general reasoning benchmark. Old ungated deployed adapters are quarantined for reevaluation.
- Source overlay layout is cosmetic, distinct from committed association or genuine neural changes. Episode boundaries are explicitly inferred.
- Keep Sleep opt-ins and the existing legacy APIs during migration. No claims of full legacy policy elimination.
- No real personal data, model, or operating desktop accessed by this implementation pass. No merge to main. Obtain successful full current CI, validate target-model training/inference and full local acceptance before a production release.

## Migration and rollback

Schema changes are additive; existing data is not replaced or cleared. The prior direct encrypted pre-migration SQLCipher snapshot mechanism uses the existing key and integrity validation before schema migration. Snapshot starts with pre-single-brain- in the configured backup directory. For offline recovery stop PODA, preserve current database and WAL/SHM separately, restore the encrypted snapshot with original key and prior app build. A restore loses later writes; export them separately first. Do not delete OS key. This is a same-profile recovery snapshot, not a portable backup. Full real-profile recovery and backup/crash cleanup are not established.

## Local acceptance procedures

1. On a disposable encrypted profile, install the tested branch package, import synthetic sessions, check event chronology, associations, explicit edits/discard and source deletion, restart, validate the snapshot recovery using a copied database.
2. Exercise VirtualDJ and Electron on the target Mac with existing authorization. Start goal, interrupt with an unrelated question, resume, close/restart app, confirm exact identity, fresh permission and no duplicate uncertain mutations. Verify actual intended effect independently before closing the objective. Exercise cross-chat and multi-objective cases and record unsupported scenarios.
3. Use the actual supported local model and disposable training data. Record source/adapter/model hashes and tokenizer/conversion details; evaluate independently reviewed held-out targets and controls with matching decoding settings, verify real adapter load and improvement, test isolation, retire/delete source and verify deployment eligibility/rollback. Do not deploy unvalidated roles.
4. Run the retrieval benchmark and paired same-model workload on the target Mac. Capture latency, prompt tokens, peak unified memory, disk and accuracy metrics. Exercise privacy including expired grants, interrupted migration/training and temp-file cleanup. No real-model results are asserted here.

## Earlier implementation ledger (historical; superseded status above)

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


## Final integration pass — December 8, 2026

This addendum supersedes earlier status statements only where supported by the changes and evidence below. It is not a declaration that every specification acceptance criterion has passed.

| Commit | Change |
|---|---|
| fcefe91 | Generic native planning and optional visual refinement; discover hosted accessibility capabilities rather than special-case Electron; remove automatic VirtualDJ-specific playback branch. Explicit optional VirtualDJ integration remains separate. |
| 6cff688 | Shared execution scope, predispatch receipt links, persistent objective dependency and priority policy, domain conflict locks and restart recovery. |
| 90f9ed9 | Sealed reviewed verification conditions, exact file/mail/native element readback and direct-tool objective scope. |
| 933e9a2 | Preserve stalled-input recovery and require explicit vision refinement. |
| 285d6eb | Shared bounded evidence selector for enabled uploaded skills, imported personalization, and coding receipts; remove independent planner/profile injections. |
| 7ed9b29 | Exact offline HF-to-GGUF reproduction, source/converter/base hashes and loss/quality gates for locally trained adapters. |
| ddde308 | Explicit persistent objective selection and multi-condition readback, with no replay of mutations. |
| d752f16, 1e452f0 | Dedicated Apple Silicon real-pretrained-model acceptance workflow using pinned public SmolLM2-135M-Instruct, disposable encrypted profile and actual llama.cpp scoring. |
| ba541b7 | Indexed large-memory candidates across retained semantic projections, bounded graph expansion, incremental backfill, and suppression of quadratic background link refresh for large profiles. |
| a6e6080 | Retain GGUF file-type metadata needed by exact checkpoint gate; persist failed loss-gate metrics; trigger model acceptance on training changes. |

### Verified and unresolved

- [Full desktop CI 47998630473](https://github.com/fennokw/PODA/actions/runs/47998630473), revision 933e9a2: native Swift build/smoke, signed application launch (5 tests), Python regressions (524 passed, 16 skipped, 8 subtests), JavaScript tests (zero failures), managed Hindsight (1 passed), artifact upload all succeeded.
- [Desktop CI 47999837368](https://github.com/fennokw/PODA/actions/runs/47999837368), revision 1e452f0: source preflight and native driver succeeded; frozen-supervisor relaunch smoke failed on an HTTP read timeout. It is not proven flaky and cannot be ignored.
- [Desktop CI 48000201267](https://github.com/fennokw/PODA/actions/runs/48000201267), revision ba541b7: source preflight, native driver and signed app build/launch passed; subsequent regression/Hindsight stages were still running when recorded.
- [Actual model CI 47999837458](https://github.com/fennokw/PODA/actions/runs/47999837458), revision 1e452f0: dependencies, pinned model download, local conversion and runtime preparation succeeded; acceptance failed before gradient training because GGUF file-type metadata was not retained by the inspector. Corrected in a6e6080; a successful real training/evaluation rerun has not been established. No adapter was automatically deployed. A failed evaluation is not a successful learning result.
- Current limits: local training identity proof supports reproducible F32/F16 standard Llama-architecture single-file GGUFs with a configured trusted converter. Quantized and other architecture training remains unsupported. A passing tiny public-model test would not establish quality on the user's actual installed models.
- Persistent scheduling policy orders ready objectives, blocks unresolved dependencies and conflicts, and supports explicit resumption. It is not proof of universal autonomous goal decomposition or scheduling across every domain. Typed verification conditions require reviewed scope; unsupported observations remain unverified.
- Common planner and tool boundaries now share cognitive resolution and objective scope. Full independent audit of every remote, voice, connector, plugin, import, deletion, and administrative API remains outstanding. Retained compatibility providers and legacy UI/layout operations are not all eliminated. Large-memory indexes are approximate and incremental, not a measured large-profile quality or latency guarantee.
- No live interaction with VirtualDJ, third-party Electron applications, the user's physical Mac or production data occurred. Existing native regression fixtures and generic capability discovery are useful but not substitutes for application/hardware acceptance. The optional direct application API is not a prerequisite for generic computer use.

Release remains gated on successful current-revision desktop and real-model CI, real hardware/application testing, full domain/legacy-policy coverage and recovery/privacy acceptance. No merge to main, production release, automatic adapter activation, or 100% completion is claimed.
