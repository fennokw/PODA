# PODA Single Brain — implementation milestone tracker

**Progress: 1 of 20 certified. Next: 2. Overall release: HOLD.**

This tracker operationalizes the original Single Brain implementation specification and handoff; it does not supersede or narrow them. Keep existing implementation and independent security controls. Work on `feat/single-brain-core`; do not merge into main or deploy adapters without authorization.

## Execution discipline

On each continuation, complete the earliest unfinished milestone. Implement, integrate, test, inspect results, fix failures, push, and audit against the milestone. Repeat until its acceptance criteria are met. Pushing a commit or queuing CI is never completion. If an external resource prevents certification, record the actual blocker and keep that milestone open. Fix regressions in earlier milestones before proceeding. Record the tested code SHA and evidence for every certification. A milestone pass does not certify the complete update.

## Roadmap

| Step | Scope | Acceptance criterion | Status |
|---:|---|---|---|
| 1 | Stable regression baseline | Architecture and integration gates pass; exact baseline recorded | PASS |
| 2 | Real neural trainer | Actual F16 model yields a numerical adapter passing identity, training-loss and regression-loss gates | Next |
| 3 | Adapter inference and quantization | F16 and Q4_K_M load, improve independent target behavior, preserve controls and support rollback | Pending |
| 4 | Unified chat/context/routing | Remove competing legacy cognitive policies; ambiguity and target selection tests pass | Pending |
| 5 | Connector execution | Email, calendar, Notion, messaging and other external integration operations inherit validated cognitive contracts and independent authorization | Pending |
| 6 | Native/local execution | Computer use, filesystem, software, GitHub, plugins and code execution have no known unbound execution, bypass or false success paths | Pending |
| 7 | Other cognitive entry points | Daily automations, projects, voice and remaining entry points consume unified brain; unattended permissions remain independent | Pending |
| 8 | Persistent generalized planning | Complex requests become durable objectives, subgoals and actionable dependencies | Pending |
| 9 | Autonomous progression | Multiple objectives progress with prioritization, resource arbitration and bounded replanning across failures and interruptions | Pending |
| 10 | Outcome verification and recovery | Valid end-state evidence required; no replay of uncertain mutations or stale approvals | Pending |
| 11 | Context and generic computer use | Actual-model reference resolution and unfamiliar application fixtures pass without app-name hardcoding | Pending |
| 12 | Unified experience and memory | Retained chronology, committed graph-edit influence, temporal retrieval, associative regions and bounded context verified | Pending |
| 13 | Procedural learning and Sleep | Verified experiences form durable, reviewed reusable procedures with provenance | Pending |
| 14 | Sequential continual neural learning | Actual successive cycles demonstrate new learning, prior retention and source-retirement enforcement | Pending |
| 15 | Generalization, preservation, identity | Independent reasoning, coding, communication and transfer tests; baseline/retrieval/neural/combined comparisons | Pending |
| 16 | Experimental neural interventions | Supported real numerical feature, activation and weight interventions measured and reversible; unsupported features clearly labeled | Pending |
| 17 | UI and diagnostics | Graph edits, objectives, learning, neural inspector, revisions, history and controls tested end to end | Pending |
| 18 | Privacy, migration and recovery | Synthetic encrypted profiles migrate safely, deletion propagates, interruption recovery and authorization invariants verified | Pending |
| 19 | Whole-system benchmarks | Paired same-model comparison with actual pre-Single-Brain architecture; latency, accuracy, resources and task outcomes | Pending |
| 20 | Final release acceptance | Final-revision audit, all applicable automated gates, macOS packaging and remaining independently achievable acceptance requirements pass | Pending |

Targets remain those of the original specification, including exact retained chronological reconstruction, at least 95% unambiguous synthetic reference accuracy, zero wrong-target mutations, zero authorization violations, zero blind replays of uncertain writes, and 100k experience-node scalability. Synthetic tests are not live user validation. Personal-profile, connected-account and physical Mac acceptance is separate.

## Milestone 1 — PASS (2026-12-08)

Starting revision: `1a1ec2a67728db23f8c267b8b1befe106d9a9b68`.

Certified **code baseline**: `1707a814d905a8a5bb72ae620aeb57e95aaf9698`. This tracker-only commit records that baseline, not a different tested implementation.

### Repaired failures

- Consolidation fixture now explicitly rejects an unbound receipt, then creates and claims the cognitive dispatch before accepting verified workflow evidence. Verification requirements are not relaxed.
- Handled project commands no longer wait on unrelated full capability or sandbox discovery probes before emitting the already-determined reply. The command still uses the existing exact authorized tool dispatch. Regression test makes full capability probing fail if invoked during the handled task-command path.
- Prior Canvas sync fixture correction included in the baseline: use the actual authorized endpoint. Focused local tests passed; no claim about a completed current macOS packaging run.

### Reproducible evidence

- [GitHub Actions architecture and integration run 48169683356](https://github.com/fennokw/PODA/actions/runs/48169683356): both jobs **success** on the certified SHA. Architecture: 101 Brain unit, 10 native routing, 1 static inventory, 3 semantic-selection and 5 verification-provider test executions; release guard 337 vetted source files, source compile, JS syntax and retrieval benchmark passed. Integration: **261 passed, 2 warnings**, 22.49 s, SQLCipher availability and execution inventory passed. Counts overlap; do not add them as unique tests.
- Local reproduction (Python 3.13.5, installed SQLCipher): architecture 120 test executions; integration **261 passed**, 1 warning in 27.09 s; targeted follow-up including work discussions, consolidation, progress, execution and project folders **55 passed**. Nine local files differing from the recovered earlier source archive matched the corresponding pushed Git blobs.
- [Desktop source preflight / build run 48169683405](https://github.com/fennokw/PODA/actions/runs/48169683405): source preflight passed when checked; complete macOS application validation is reserved for final release acceptance.
- Static inventory reports zero violations under its defined rules; this is not proof of exhaustive runtime authority.

Synthetic 64-dimensional in-memory retrieval benchmark (CI; 24 queries per size):

| Nodes | Indexed correct top-1 | Indexed median / p95 ms | Bounded baseline median / p95 ms |
|---:|---:|---:|---:|
| 1,000 | 24/24 | 5.834 / 6.060 | 18.522 / 19.727 |
| 10,000 | 24/24 | 12.183 / 14.037 | 78.962 / 81.474 |
| 100,000 | 24/24 | 43.559 / 45.309 | 81.031 / 87.044 |

This measures indexed synthetic retrieval, not actual model reasoning or the pre-Single-Brain whole-system benchmark.

### Post-push audit and limitations

The milestone 1 gates are satisfied. Consolidation and task commands retain existing security checks. No trainer settings or model acceptance thresholds changed. The earlier project-command timeout was not reproduced in isolation; redundant blocking probes were removed and the full integration gate now passes locally and on CI. The original specification remains unfulfilled as a whole. No live personal data, physical computer use, full current desktop packaging or actual model-learning acceptance is certified here.

Proceed with milestone 2, starting from this baseline. Review the outstanding real-model run and preserve exact identity, loss and independent regression gates. Do not mark it complete on worker success alone.
