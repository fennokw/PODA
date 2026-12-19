# Single Brain — enforcement pass traceability and acceptance

**Historical audit (December 8).** The later exact-source repository-side release qualification and remaining owner-side validation scope are recorded in [the milestone tracker](PODA_SINGLE_BRAIN_MILESTONES.md#december-19--final-repository-side-release-qualification). The HOLD decision below describes the earlier revision, not the final qualified code.

**Release decision: HOLD.** Date: 2026-12-08. Authoritative source: the supplied 706-line original PODA_Single_Brain_Implementation_Spec.md (including §§4–22 and phases 0–10), plus the third audit. Starting revision: 75d1545f1c02b7a55c6a6c86b064d4e83dbd9a04. This document is not a certification. Evidence refers to the specific tested commits, not automatically to subsequent revisions. No production merge or adapter deployment is authorized.

## Changes in this pass

| Commit | Implementation |
|---|---|
| a1392429f7f437510a5e8e749ab0cd1b33dd873c | Durable mandatory cognitive contract for registered tools, proposal hash binding, exact direct typed and artifact operations. |
| cbce0faebf74e46bea951bd4d420e96952740737 | Real multi-projection LoRA training and public synthetic output diagnostics. |
| 44838b60c0c89095a194e43d9da55ff924584281 | Typed calendar, GitHub, project, automation and messaging readback; local/Google calendar proposal binding. |
| 5361e733864b2f6a40921f98a0a5878a9c3653d8 | Persistent opt-in reviewed readback scheduling with leases, deadlines, bounded retries and startup lifecycle. Receipt identity check for observations. |
| 1883d68a8d4511d71312e10a2ae16589e2317734 | Bounded cross-stream reference candidates for local classification, structured resume selection, independent public replay examples and lower learning rate. |
| 9799929c0c8b7dd5ee885e2b40fd35e239435fff | Explicit task/checklist confirmations routed through registered tools, remove unconditional calendar prompt injection, remove VirtualDJ-specific goal verification mapping, static inventory regression guard. |

## December 8 continuation: repository-side integration evidence

Latest tested implementation revision: `d90f85d273aca10ac2c5a7d488a38214c7fe6071`.

- [Architecture and integration gates](https://github.com/fennokw/PODA/actions/runs/48156278358): both successful; 175 focused integration tests passed, 2 warnings. Architecture jobs passed 98 Brain unit, 10 native routing, 3 semantic selection and 5 verification provider tests, plus the static execution inventory, source compilation and JavaScript checks. These counts overlap with the focused integration tests and must not be added as unique cases.
- Persistent hierarchy, combined prerequisite view, reviewed one-shot plans, safe explicit resume, expired-lease fencing and graph/inspector integration are implemented. Scheduling retains exact immutable approval and independent permission checks. Optional adapter-specific transport remains supported through trusted capability descriptors rather than named-app cognitive routing.
- Mapped Notion operations, rendered and generated artifact dispatch, and transaction-bound receipts are integrated. The earlier FTS constructor failure on initial receipt insertion was corrected by reserving the writer transaction before trigger compilation.
- SQLCipher synthetic legacy-profile fixture exercises encrypted backup, interrupted migration rollback, repeated initialization, integrity checks, retained chronological relationships and restore. No user's real profile was modified.
- Synthetic indexed recall benchmark, 24 queries per size, 64 dimensions: 1k nodes median 6.895 ms versus bounded baseline 22.685 ms; 10k 14.780 versus 99.392 ms; 100k 51.402 versus 100.517 ms (p95 53.944 versus 111.611 ms). Indexed exact-target coverage/top-1 24/24 at all three sizes; 100k baseline top-1 0/24 under its bounded candidate selection. 100k build 18.701 s, SQLite 209.37 MiB. These are synthetic retrieval measurements, not whole-agent or actual-user-profile claims.
- [SmolLM2-1.7B real-model run](https://github.com/fennokw/PODA/actions/runs/48151623084): exact F16 and deterministic Q4_K_M identity, actual training and adapter loading succeeded sufficiently to score held-out runtime outputs. Target 0/4 to 4/4 on both formats. F16 controls 3/4 to 2/4, one regression; Q4_K_M controls 1/4 to 2/4, zero regressions among previously correct controls. Both failed the unchanged control floor. No deployment and no passing second cycle.
- [Qwen2.5-1.5B qualification](https://github.com/fennokw/PODA/actions/runs/48155362737): separate pinned checkpoint selected because the previous baseline failed the strict control floor. Both formats in progress at this entry; test cases and thresholds were not weakened.
- [Full macOS suite](https://github.com/fennokw/PODA/actions/runs/48156278326): pending at this entry. Earlier full run on an intermediate revision had 542 passes, 16 skips and one fixture failure. Fixture corrected and included in successful focused gate; the complete current desktop suite is not certified.

Release remains HOLD until required gates actually pass. Remaining gaps include full same-model paired whole-system benchmark, full current desktop suite, sequential actual-model acceptance, exhaustive legacy authority audit, and live real-app/user-profile validation. No production merge, adapter deployment, or complete sole-authority claim.

## Original specification requirements

Status labels are exactly: Implemented and validated; Implemented but not validated; Partially implemented; Not implemented; Blocked by unavailable resources. “Validated” is scoped to the specific requirement and tested revision.

| Original spec | Implementing files / runtime entry | Canonical data / ownership | Test and actual evidence | Limit / status |
|---|---|---|---|---|
| §§0–3, vision and audit | brain/*, runtime/db.py; application startup | Existing encrypted DB; no parallel graph database | Full original spec reopened; starting commit desktop CI passed | Complete sole-authority proof and baseline audit not achieved. **Partially implemented** |
| §4, canonical graph and typed entities | brain/experiences.py, graph.py, associative.py; DB migration and source projections | messages, memory_nodes, brain_events and typed relations | Baseline full CI; chronology and graph fixtures | All entity/observation sources not exhaustively integrated. **Partially implemented** |
| §5, chronology, validity, branches | brain/experiences.py, lineage.py, graph.py | brain_events, canonical messages and source links | test_brain_context_unit.py; baseline CI | Full retained-profile reconstruction and concurrent edit/regenerate proof incomplete. **Partially implemented** |
| §6, overlapping semantic regions / 3D editing | brain/regions.py, associations.py, topology.py; Brain UI | Event vectors, region memberships, committed weights and revisions | Existing region/weight tests; baseline CI | Hardware/UI acceptance and full concurrent learning checks incomplete. **Partially implemented** |
| §7, associative recall | brain/associative.py, graph.py, vector_index.py, memory_index.py, context.py | Canonical source nodes and rebuildable indexes | Synthetic retrieval benchmark below, committed-weight tests | Same-model semantic QA benchmark absent. **Partially implemented** |
| §8, context before routing | brain/context.py, classifier.py, contract.py; chat/router.py, agent/orchestrator.py | Resolution, source IDs and graph evidence | New test_brain_semantic_selection.py; earlier source preflight | Shared native intent, follow-up and read-only routing now consume the cognitive contract; independent provider and compatibility policy coverage is not exhaustive. **Partially implemented** |
| §9, persistent objectives, continuity | brain/objectives.py, progress.py, execution.py, scheduler.py; Brain API / startup worker | brain_objectives, brain_steps, dependencies, proposals, receipts, verification jobs | test_brain_execution_unit.py (initial enforcement preflight passed; later lease tests pending) | Hierarchy and reviewed one-shot plan scheduling now implemented with dependencies, deadlines and execution lease fencing; unrestricted unattended mutations are deliberately excluded. **Partially implemented** |
| §10, procedural learning | brain/learning.py, consolidation.py; Sleep worker | Reviewed experience and procedure revisions | Baseline CI; candidate and review tests | Demonstrated procedural transfer on actual user tasks outstanding. **Partially implemented** |
| §11, model routing, budgets and performance | brain/context.py, vector_index.py, memory_index.py; runtime/inference.py | Bounded context and source-index projections | 1k/10k synthetic benchmark below | 100k synthetic-node benchmark now passed; same-model token, RAM, disk and live UI tests remain outstanding. **Partially implemented** |
| §12, compatible adapter registry/actual inference | brain/neural.py, adapter_quality.py, runtime/inference.py | Fingerprinted checkpoints, encrypted artifacts, quality registry | Run 48000633871 generated/loaded real adapter; baseline and candidate measured | Target behavior failed, role not approved; cross-model and concurrent isolation need full acceptance. **Partially implemented** |
| §13, training and consolidation | brain/training.py, training_worker.py, checkpoint_identity.py; training worker | Reviewed examples, source groups, jobs, adapter revisions | Two actual MPS training runs; both rejected at different acceptance gates | Exact quantized reconstruction and real gradient training established; sequential behavioral retention and generalization still require passing model gates. **Partially implemented** |
| §14, neural features/steering | brain/features.py; Brain experimental interface | Feature experiments and model-bound evidence | Earlier experimental tests; full actual causal measurement not verified in this pass | **Partially implemented** |
| §15, direct weight editing | brain/patches.py; experimental Brain interface | Reversible model-bound patch artifacts | Earlier numerical patch tests; no current-revision real forgetting/locality evidence | **Partially implemented** |
| §16, identity/personality | brain/references.py, context.py, existing settings and prompts | User-owned preferences, provenance | Prior integration tests | Full independent policy elimination and personality consistency not established. **Partially implemented** |
| §17, UI | Brain router and web UI, existing graph views, diagnostics | Projections of canonical DB, revision history | Baseline full desktop CI | Hierarchy and plan scheduling are exposed in the Brain UI; live inspectability and large-profile UI testing outstanding. **Partially implemented** |
| §§18–19, API and migration | runtime/db.py; brain/execution.py, scheduler.py, router.py | Additive migration markers, SQLCipher DB | Baseline encrypted migration tests; new enforcement schema preflight | Interrupted migration/restore on actual existing user profile not done. **Partially implemented** |
| §20, privacy and consistency | brain/privacy.py, training.py, checkpoint_identity.py, security/* | SQLCipher, reviewed artifacts, source invalidation | Baseline privacy/deletion fixtures, real training checkpoint digest | Physical erasure not claimed; full backup/restore, temporary artifacts/crash and permissions matrix unverified. **Partially implemented** |
| §§21–22, real native application acceptance | agent/native_workflow.py, native_routing.py, computer_use.py, Swift driver | Fresh native observations, permission tickets, receipts | Baseline native routing/desktop tests, not actual third-party app interaction | User's Mac, VirtualDJ, Electron and unfamiliar live apps unavailable in current environment. **Blocked by unavailable resources** |
| §§21–22, paired same-model end-to-end benchmarks | tools/brain_retrieval_benchmark.py, real-model harness | Synthetic benchmark data / public model | Index benchmark only, no paired pre-Single-Brain inference suite | **Not implemented** |
| §§21–22, complete release acceptance | .github/workflows/desktop.yml and actual model workflow | GitHub Actions evidence | Starting revision passes; latest revision queued at last check | **Partially implemented** |

## Third audit acceptance matrix

| Requirement | Runtime / data / evidence | Remaining gap / status |
|---|---|---|
| 1 Mandatory contracts | brain/execution.py: scope, resolved_plan, approved_plan, bind_proposal, open_dispatch, check_dispatch, before_dispatch; agent/tools.py and receipts.py; brain_dispatch_contracts and brain_proposal_contracts; enforcement unit tests + static inventory | Registered tool and normal proposal paths enforced, not every direct legacy route. Ephemeral scopes allowed; old pending proposals must be regenerated. **Partially implemented** |
| 2 Structured semantics | context.py, classifier.py, contract.py, objectives.resume_candidate; local bounded candidate selection; user-approved memory only | Real classifier validation of implicit cross-stream continuation, target resolution and routing coverage pending; deterministic fallback remains. **Partially implemented** |
| 3 General scheduler | scheduler.py, execution.py, progress.py; brain_verification_jobs and objective dependencies; lifespan, schedule-verification API; lease/dependency unit test | Hierarchy and reviewed immutable plan scheduling with existing permissions now implemented; unattended replanning is not blanket authorization. **Partially implemented** |
| 4 Typed verification | verification.py, execution.READBACK, calendar/service.py, GitHub and messaging provider payloads; test_brain_verification_providers.py | No complete browser/external plugin/code test verification; calendar participant identity missing; cross-service state not atomic, delivery not established. **Partially implemented** |
| 5 Legacy consolidation | task/checklist confirmations via exact direct dispatcher; no unconditional calendar context; tools/brain_execution_audit.py | Static analysis is a candidate inventory, not exhaustive call graph; further legacy routes below. **Partially implemented** |
| 6 Continual learning | training worker, review and source identity, adapter_quality, public real-model harness | Real gradient learning measured; no candidate passed behavior/preservation acceptance; retention, eight categories, sequential and retrieval-vs-neural factorial tests absent. **Partially implemented** |
| 7 Semantic-neural lineage | source/experience links, reviewed examples and adapter/model fingerprints; features/patches experimental | No direct graph-node to weight correspondence claimed. Complete cross-mode behavior evidence absent. **Partially implemented** |
| 8 Generic computer use | generic app/window discovery, native visual/accessibility operations, explicit readback; removed VirtualDJ special goal-verification mapping | Real unfamiliar GUI, VirtualDJ, Electron and other hardware scenarios cannot run here. **Blocked by unavailable resources** |
| 9 Visualization | existing Brain views, graph/association/region revisions, objective and trace APIs | Full integrated inspector and schedule UI plus live restart/concurrency acceptance outstanding. **Partially implemented** |
| 10 Privacy/recovery | additive SQLCipher migrations; existing permission checks and adapter gates; expired verification lease reclaims read only | Synthetic encrypted existing-profile migration, rollback, idempotence and restore validated; actual personal profile and complete artifact-residue audit remain outstanding. **Partially implemented** |
| 11 Performance | actual indexed benchmark at 1k/10k | Paired same-model whole-system and same-model comparison outstanding; 100k synthetic benchmark completed. **Partially implemented** |
| 12 Final gates | current source tests, real-model workflow, desktop CI | Current revision unvalidated; two model experiments failed. **Partially implemented** |
| 13 Deliverables | This versioned matrix, implementation commits, reproducible commands, measured reports, static candidate inventory | No false final sole-authority certification; exhaustive dependency map needs complete audit. **Partially implemented** |

## Execution-entry inventory and dependency map

Before: chat heuristics, independent native matching, calendar context injection, remote/scheduled planners and direct UI tools could select/dispatch actions independently; receipts were recorded after or alongside effects without a required cognitive binding.

After (registered execution, implemented):

```mermaid
flowchart TD
  A[Chat / Work Discussion / remote / scheduled / plugin] --> B[Brain context resolution]
  B --> C[Resolved planner or native planner]
  C --> D[Contract-bound immutable proposal or read operation]
  E[Exact user structured command] --> D
  D --> F[Independent grants and approvals]
  F --> G[Check and claim durable dispatch contract]
  G --> H[Registered tool handler]
  H --> I[Receipts and typed observations]
  I --> J[Persistent objective and reviewed verification]
  J --> K[Opt-in readback scheduler]
  K --> D
  I --> L[Reviewed experiences / learning candidates]
  L --> M[Optional local adapter trainer and strict validation]
  M --> B
```

This describes the intended registered execution path, not a proof that every direct HTTP handler has been migrated.

| Entry / compatibility component | Current classification and remaining exposure |
|---|---|
| chat/router.py; work discussion, attachments and voice-originated chat | Shared context and scoped stream; artifact writes have a typed child scope; exact task/checklist commands bind before dispatch. Some pre-stream routing/retry and material selection remains legacy. |
| agent/orchestrator.py; agent/native_workflow.py | Decorated resolved planners; durable proposal binding before emission, approved plan hash check. Native target fallback remains. |
| agent/router.py; direct tool API | Explicit user-supplied typed operation, no automatic adoption of chat history; existing confirmation required. |
| daily_updates/service.py, checkpoints.py | Scheduled chat context and existing explicit policy/checkpoint enforcement; no automatic cross-chat personal recall. Direct delivery and connector internals need separate audit. |
| messaging/remote.py, service.py; voice service | Registered planner for agent tools; transport reply and transcription/speech are explicitly scoped transport/infrastructure, not arbitrary model-directed tool actions. Exhaustive live remote/voice audit still required. |
| chat/plugins.py / software router | Explicit mention catalog and tool allowlists preserved. Direct harness/configuration HTTP routes require separate review. |
| connectors/calendar/service.py | Registered create/update/archive/read; exact direct local/Google calendar proposal now bound. |
| connectors/notion/mapping.py | Explicit mapped Notion operations now bind to the Brain dispatch contract, preserving mapped payload, approval and duplicate handling; focused integration tests pass. |
| project_manager/folders.py, checklists.py, tools.py | Exact user confirmations now use registered dispatcher. Direct interactive editing endpoints and schedule synchronization internals remain to audit. |
| Filesystem, code, GitHub, Internet, memory tools | Registered calls must carry contract. Direct sandbox downloads, explicit management/edit endpoints, security and model installer are separate user/infrastructure boundaries; dynamic invocation audit still required. |
| memory/retrieval.py, Hindsight, imported profiles, skills | Optional evidence sources combined in Brain context; not permission grants. Residual legacy retrieval, standalone management APIs and prompt/working-context policies still need consolidation and coverage audit. |
| runtime/inference.py, maintenance, backup, model registry, embedding worker | Infrastructure: no artificial objective needed. Existing security remains independent. Maintenance must not become an unscoped agent command route. |
| brain/scheduler.py | Explicit readback consent, persisted version and due time, bounded retries, leases; no mutation replay. Cancellation cannot forcibly stop an already-running external read. |

Run `python3 tools/brain_execution_audit.py` to enumerate static candidate entry points. The guard rejects new direct typed-dispatch call sites outside the reviewed allowlist and raw registered handler calls outside tools.py. It does not prove every indirect call or connector endpoint is safe; do not describe it as a complete dependency audit.

## Actual evidence ledger

- **Starting revision** 75d1545f1c02b7a55c6a6c86b064d4e83dbd9a04: [desktop run 48000764963](https://github.com/fennokw/PODA/actions/runs/48000764963) success; 5 backend tests, 527 tests passed, 16 skipped, 8 subtests passed, managed Hindsight 1 passed/6 deselected. This is not the final revised branch.
- **a1392429**: [desktop run 48133285030](https://github.com/fennokw/PODA/actions/runs/48133285030), source preflight passed 88 Brain unit + 10 native routing tests; full macOS job still running when checked. Later pushes cancelled intermediate desktop runs.
- **Actual model #1**, a6e6080862d1a0601b147ab210e5cb57abdb1a10: [run 48000633871](https://github.com/fennokw/PODA/actions/runs/48000633871), [report](https://github.com/fennokw/PODA/actions/runs/48000633871/artifacts/16140353676). Public SmolLM2-135M-Instruct checkpoint, exact F16 GGUF reconversion; MPS 200 steps, rank 4, eval loss 6.098669 → 3.067138; control 2.902249 → 2.838775; 37.53 s; raw peak RSS 844283904 bytes. Actual llama.cpp target accuracy 0/4 → 0/4, control 0/4 → 1/4; behavior gate failed. No deployment.
- **Actual model #2**, cbce0faebf74e46bea951bd4d420e96952740737: [run 48133510857](https://github.com/fennokw/PODA/actions/runs/48133510857), [report](https://github.com/fennokw/PODA/actions/runs/48133510857/artifacts/16201158416). MPS 200 steps rank 8 across eight projections; eval loss 6.098669 → 0.000662781, control 2.902249 → 4.580753; 66.442 s, raw peak RSS 842006528 bytes. Failed preservation gate before candidate inference scoring. No deployment.
- Exact base SHA-256 a6ab51fe8af348755475e5b479d6142edf7ff4187a47de1c32023b7faf7080c8; source tree SHA-256 e90079012310c778f08cbf24774095c888ddc61380880750a1964fb4343ce495.
- **Replay experiment**, 1883d68a8d4511d71312e10a2ae16589e2317734: [run 48135394273](https://github.com/fennokw/PODA/actions/runs/48135394273), queued at last check. Six independent public training replay prompts; lower learning rate; original eval/control prompts and thresholds unchanged. Not validated.
- **Integration revision** 9799929c0c8b7dd5ee885e2b40fd35e239435fff: [desktop run 48136053657](https://github.com/fennokw/PODA/actions/runs/48136053657) pending at last check; subsequent documentation/test-workflow commit needs its own current CI.
- Direct clone access unavailable in this environment; changes were made using authenticated GitHub repository operations. No physical user Mac or live user applications available. CI queued/running results must not be counted as passes.

### Synthetic retrieval benchmark (a1392429 source preflight)

12 queries per size, 64-dimensional synthetic vectors, exact comparison as defined by tools/brain_retrieval_benchmark.py. Not a pre-Single-Brain whole-system comparison.

| Nodes | Baseline median / p95 ms | Indexed median / p95 ms | Top-1 baseline/indexed | Candidate coverage | Mean candidates | SQLite MiB | Build s |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1000 | 22.272 / 23.772 | 6.734 / 6.951 | 12/12 and 12/12 | 12/12 | 281 | 2.09 | 0.177 |
| 10000 | 94.873 / 107.413 | 13.751 / 19.556 | 4/12 and 12/12 | 12/12 | 546.2 | 20.84 | 1.677 |

The original full same-model paired comparison, including historical/temporal/semantic accuracy, wrong targets, duplicate writes, continuation and verified completion, prompt tokens, inference latency, memory, disk and UI responsiveness remains unperformed.

## Reproduction

On a checkout of the exact revision, use the repository's pinned runtime/dependencies and isolated test profile. Do not run destructive or synthetic tests against personal data.

```sh
python3 -m unittest discover -s tests -p 'test_brain*_unit.py' -v
python3 -m unittest discover -s tests -p 'test_brain_verification_providers.py' -v
python3 -m unittest discover -s tests -p 'test_brain_semantic_selection.py' -v
python3 -m unittest discover -s tests -p 'test_brain_execution_inventory.py' -v
python3 tools/brain_execution_audit.py
python3 tools/brain_retrieval_benchmark.py --sizes 1000 10000 --queries 12
python3 tools/brain_retrieval_benchmark.py --sizes 1000 10000 100000 --queries 24
# On configured test runtime:
python -m pytest -q test_backend.py
python -m pytest -q tests
```

For real-model acceptance, reproduce the exact pinned source model, local converter, F32/F16 checkpoint, llama.cpp and isolated encrypted profile configured by the actual-model GitHub workflow. With that environment initialized:

```sh
python tools/brain_real_model_acceptance.py --source /absolute/pinned/source --gguf /absolute/exact-reconverted.gguf --steps 200 --report /absolute/test-report.json
```

Quantized inference training is not supported by the current exact-reconversion gate. A technically valid future approach would prove the corresponding canonical source and deterministic conversion/quantization pipeline, architecture/tokenizer/tensor layout and exact GGUF fingerprint; train compatible low-rank parameters on the verified source; evaluate the adapter on the *actual intended quantized runtime*, not directly modify quantized tensor bytes. This is a design direction, not implemented or validated.

**Remaining release gates:** exhaustive entry-point migration and runtime contract tests; general hierarchical objective execution and verification; actual sequential learning with independent retention and interference evaluations; all privacy, migration, backup/restore and deletion tests on real profile; same-model paired workload; full current-revision CI; live authorized Mac application acceptance. No production readiness claim.


### Subsequent CI corrections

- Full integration run [48133285030](https://github.com/fennokw/PODA/actions/runs/48133285030) on `a1392429`: 527 passed, 16 skipped, 1 failed (calendar proposal cross-provider test; initial contract migration did not bind this proposal). The later calendar proposal change requires revalidation.
- Source preflight [48136586328](https://github.com/fennokw/PODA/actions/runs/48136586328) on `26711952`: 87 of 89 Brain unit tests passed; two optional playback verification regressions. The trusted terminal observation mapping is now supplied through an agent capability registry, with an optional adapter descriptor separate from Brain progress. Existing assertions are unchanged. This preserves compatibility, not proof of live playback, general computer use, or universal reviewed verification. New CI is required.
