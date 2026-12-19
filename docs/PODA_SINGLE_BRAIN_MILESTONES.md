# PODA Single Brain — implementation milestone tracker

**Progress: 20 of 20 repository-side gates passed. Release candidate: QUALIFIED (owner-authorized calibrated Q4; physical Mac and real 10 GB export validation remain owner-side).**

This tracker operationalizes the original Single Brain implementation specification and handoff; it does not supersede or narrow them. Keep existing implementation and independent security controls. Work on `feat/single-brain-core`; do not merge into main or deploy adapters without authorization.

## Execution discipline

On each continuation, complete the earliest unfinished milestone. Implement, integrate, test, inspect results, fix failures, push, and audit against the milestone. Repeat until its acceptance criteria are met. Pushing a commit or queuing CI is never completion. If an external resource prevents certification, record the actual blocker and keep that milestone open. Fix regressions in earlier milestones before proceeding. Record the tested code SHA and evidence for every certification. A milestone pass does not certify the complete update.

## Roadmap

| Step | Scope | Acceptance criterion | Status |
|---:|---|---|---|
| 1 | Stable regression baseline | Architecture and integration gates pass; exact baseline recorded | PASS |
| 2 | Real neural trainer | Actual F16 model yields a numerical adapter passing identity, training-loss and regression-loss gates | PASS |
| 3 | Adapter inference and quantization | F16 and Q4_K_M load, improve independent target behavior, preserve controls and support rollback | PASS — actual CPU lifecycle; Mac release verification outstanding |
| 4 | Unified chat/context/routing | Remove competing legacy cognitive policies; ambiguity and target selection tests pass | PASS — canonical chat routing and expanded regressions |
| 5 | Connector execution | Email, calendar, Notion, messaging and other external integration operations inherit validated cognitive contracts and independent authorization | PASS — exact provider claims, independent grants and connector regressions |
| 6 | Native/local execution | Computer use, filesystem, software, GitHub, plugins and code execution have no known unbound execution, bypass or false success paths | PASS — exact local/provider claims, verified readbacks and regression gates |
| 7 | Other cognitive entry points | Daily automations, projects, voice and remaining entry points consume unified brain; unattended permissions remain independent | PASS — occurrence-bound unattended authority, exact project/voice/record effects, Linux and macOS gates |
| 8 | Persistent generalized planning | Complex requests become durable objectives, subgoals and actionable dependencies | PASS — persistent semantic and exact action graphs, revision and dependency enforcement, Linux/macOS gates |
| 9 | Autonomous progression | Multiple objectives progress with prioritization, resource arbitration and bounded replanning across failures and interruptions | PASS — unified admission, concurrent reviewed work, bounded recovery drafts, Linux/macOS gates |
| 10 | Outcome verification and recovery | Valid end-state evidence required; no replay of uncertain mutations or stale approvals | PASS — typed comparison evidence, exact recovery inspection, stale-approval fencing, Linux/macOS gates |
| 11 | Context and generic computer use | Actual-model reference resolution and unfamiliar application fixtures pass without app-name hardcoding | PASS — 20/20 exact reference identities, zero wrong targets, both unfamiliar UI fixtures and regression gates passed |
| 12 | Unified experience and memory | Retained chronology, committed graph-edit influence, temporal retrieval, associative regions and bounded context verified | PASS — cross-stream lineage, historical source version, production chat and timeline wiring; all four exact-revision qualification workflows passed |
| 13 | Procedural learning and Sleep | Verified experiences form durable, reviewed reusable procedures with provenance | PASS — durable queue and crash recovery, full typed proof sets, revisioned review, actual local-model recall and fresh planner reapplication, Linux/macOS gates |
| 14 | Sequential continual neural learning | Actual successive cycles demonstrate new learning, prior retention and source-retirement enforcement | PASS — exact release F16 and calibrated Q4 two-cycle numerical/runtime qualification, retention and source retirement |
| 15 | Generalization, preservation, identity | Independent reasoning, coding, communication and transfer tests; baseline/retrieval/neural/combined comparisons | PASS — learned 4/4 vs 0/4; all baseline-correct independent controls preserved in all three candidate modes |
| 16 | Experimental neural interventions | Supported real numerical feature, activation and weight interventions measured and reversible; unsupported features clearly labeled | PASS — measured actual feature/activation and numerical tensor intervention, exact rollback and immutable base |
| 17 | UI and diagnostics | Graph edits, objectives, learning, neural inspector, revisions, history and controls tested end to end | PASS — actual Chromium Brain views, import/graph and objective controls, association revisions, neural inspector/experiment; trainer backend verified |
| 18 | Privacy, migration and recovery | Synthetic encrypted profiles migrate safely, deletion propagates, interruption recovery and authorization invariants verified | PASS — encrypted migration/restore, atomic import failure/cancel, tombstones and FTS residue cleanup |
| 19 | Whole-system benchmarks | Paired same-model comparison with actual pre-Single-Brain architecture; latency, accuracy, resources and task outcomes | PASS — bounded paired baseline/current ordinary and dated recall plus verified CSV outcome, resource/latency evidence; separate actual native and scalability gates |
| 20 | Final release acceptance | Final-revision audit, all applicable automated gates, macOS packaging and remaining independently achievable acceptance requirements pass | PASS — all seven exact-source automated qualification workflows including Apple Silicon package; owner-side live validation separate |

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


## Milestone 2 — PASS (2026-12-09)

Starting revision: `42eefb4603c4e8500492f6daa4d47b949da60888`.

Certified **code baseline**: `e6e0fe7049397e34e0a3190c1033023b661e20b9`. The certification commit restores this exact tested source tree (apart from this tracker). It is a forward commit, not a force push. The optional follow-up optimization at `f2bdf63b4c0fa841b1030a055825cf9461eb5867` remains in history; its 80-step qualification [48250970775](https://github.com/fennokw/PODA/actions/runs/48250970775) was still unqualified when inspected. No numerical improvement or failure is claimed for that experiment. Retain the already verified implementation rather than ship an unqualified change.

### Implementation

- Earlier Qwen mixed-precision runs encountered nonfinite gradients; subsequent full FP32/eager-attention run [48165256351](https://github.com/fennokw/PODA/actions/runs/48165256351) failed after approximately 31 minutes, consistent with the 30-minute worker deadline. Preserve full-precision Qwen gradients and reject nonfinite results.
- Cache only the frozen decoder prefix and frozen teacher log probabilities. Capture real layer metadata (including causal masks and rotary data), compare replay against the full original forward before using it, and keep caches bounded to private job-local RAM. Fall back to full forward on an activation-cache budget miss. No model files or base weights are modified.
- Add safe timeout classification, numerical forward/gradient parity regression tests, and a distinct training-only acceptance job. The full F16/Q4_K_M behavioral and sequential acceptance workflow and all original thresholds remain unchanged.
- Repair the remaining intermittent project command regression: exact slash commands still resolve through the Brain and execute the existing authorized tool, but skip unnecessary model/history retrieval. A finite 15-second test polling deadline accommodates slow CI scheduling; the no-probe assertions and functional assertions remain. Three additional isolated repetitions passed locally.
- Optional frozen-prefix parameter release and 80-step budget were experimentally tested with local numerical and integration checks. They are deliberately not included in the certified tree because a real-model result was not yet available. No user involvement is required for further evaluation.

### Actual Qwen numerical results

Pinned public checkpoint: Qwen/Qwen2.5-1.5B-Instruct, revision `fb163acb387a011a0cd205b259aa1b253299a05d`. Actual MPS, FP32 training, rank 8, 8 attention-output/MLP-down projections across the last four layers. Dataset: 12 reviewed training, 2 held-out, 2 loss-control examples; original synthetic prompts retained. No personal data.

| Experiment | Held-out loss before / after | Control loss before / after | Selected step / budget | Worker elapsed | Numerical gate |
|---|---:|---:|---:|---:|---|
| F16 dedicated trainer qualification | 4.129266858 / 0.064840160 | 0.533534812 / 0.122765160 | 60 / 200 | 1179.960 s | PASS |
| F16 full acceptance (first cycle) | 4.129266858 / 0.128073748 | 0.533534812 / 0.121734627 | 60 / 200 | 1077.416 s | PASS |
| Q4_K_M full acceptance (first cycle) | 4.129266858 / 0.004563270 | 0.533534812 / 0.112507678 | 200 / 200 | 1232.908 s | PASS |

The independent trainer-only job [48247934661](https://github.com/fennokw/PODA/actions/runs/48247934661) completed successfully, [report artifact 16258474907](https://github.com/fennokw/PODA/actions/runs/48247934661/artifacts/16258474907). Registered candidate `b5190ee88b834e3197960804fdd64790`, nonzero B norm 1.8847610646, A delta norm 4.2394073548. Exact source SHA256 `e22b149d84618d4085bf35bac9a21a7e50631e9a50a9db7e68da3800d0e51a66`, base F16 SHA256 `129b9ad1b1e225f7d60baa4c62560faf957fe1819ef52eda7343dd964cbf6999`, converter SHA256 `297502d115010e97b996e20dc9cdcfc90ee293df9b616259e5a646b64f410630`. Exact local reconversion verified; candidate left undeployed. Peak worker RSS reported 2,311,766,016 bytes; this is process RSS, not total unified-memory use. The dedicated and full F16 reports were downloaded and independently checked against the existing checkpoint verifier and loss inequalities. Both pass the unchanged condition: improved held-out loss and control loss at most baseline + 0.05.

### Regression evidence on certified code

- [Architecture and integration CI 48247934696](https://github.com/fennokw/PODA/actions/runs/48247934696): both passed. Local architecture 121 test executions and full integration 262 passed (one warning); local PyTorch numerical test ran, whereas optional dependency tests can be skipped on ordinary CI.
- [macOS desktop CI 48247934547](https://github.com/fennokw/PODA/actions/runs/48247934547): complete signed packaging and launch, 5 packaged-backend smoke tests, 555 Python regression tests passed, 17 skipped, 8 subtests passed; frontend and Hindsight tests passed. [App build artifact 16258176966](https://github.com/fennokw/PODA/actions/runs/48247934547/artifacts/16258176966). This is a CI artifact, not a release or a personal-Mac test.
- Local static inventory: 55 entries, zero violations within its scope. Separate synthetic causal-attention test: exact teacher-log-probability and adapted-gradient parity. Local synthetic timing showed 8.785 ms versus 2.546 ms median full versus cached forward/backward (20 paired repetitions); this is not Qwen throughput.

### Explicit scope boundary / next milestone

The full behavioral job [48247934521](https://github.com/fennokw/PODA/actions/runs/48247934521) did **not** pass. F16 and Q4_K_M both trained, verified the intended checkpoint, loaded an actual adapter, and improved independent target answers from 0/4 to 4/4; independent control answers went from 3/4 to 4/4 with zero regressions among originally correct cases. The baseline control floor requires 4/4, so both were correctly rejected. [F16 report](https://github.com/fennokw/PODA/actions/runs/48247934521/artifacts/16258629053), [Q4_K_M report](https://github.com/fennokw/PODA/actions/runs/48247934521/artifacts/16259740730). Do not weaken or silently replace this suite; resolve the baseline-control failure under Milestone 3, establish actual compatible inference and rollback, then continue the separate sequential retention gates. The observed single-cycle improvements are not universal generalization, a complete continual-learning result, or production deployment.

Milestone 2's numerical acceptance requirements are met on the exact certified code. Milestones 3–20 remain open and `main` remains untouched.


## Milestone 3 — IN PROGRESS (2026-12-09)

Starting revision: `3432202d99c6c92005059120280a3b339c0abb80`.
Current implementation/test revision: `548a2745b29250ed2af3e6a8b694eb2e26ddc160` (production implementation `2ef3952f79b54e173ac8d80611c9952d764d1a5d`; subsequent diagnostic-only changes). The tracker does not certify Milestone 3 while actual model tests are unfinished.

### Implemented and audited

- Verify exact base/adapter/model fingerprints at deployment, materialization and inference; check the private pinned llama.cpp server's reported adapter path and scale. Include exact identity in the worker reuse signature, close rejected stale workers and keep adapter-free and adapted contexts separate.
- Add explicitly reviewed reversible deactivation (evaluated state), explicit redeployment, and independent permanent retirement. Persist evaluation-policy version and quarantine outdated deployed artifacts once, with an idempotence test. No deployment without current held-out role approval.
- Use a common general exact-response-format rule in ordinary chat and both branches of the isolated behavioral comparison. Baseline and adapted decoding use the same fixed seed, temperature, and context; the evaluation includes no memory facts, tools, example answers or benchmark-specific hints.
- Add real-model baseline-control preflight and disposable encrypted-profile lifecycle acceptance: train/register, evaluate, select, deploy, verify actual streamed response, reject foreign checkpoint, switch to unselected baseline, reactivate, roll back, reject stale selection, restore baseline, redeploy, and finally deactivate and recheck immutable base hash. No user profile or production adapter is deployed.
- A repeated F16 trainer run reported an intermittent activation-cache equivalence failure. Keep the original tolerance; reject non-equivalent cached examples and execute the unchanged full forward for those examples. Synthetic numerical tests verify fallback and unchanged gradients.
- Original 16 held-out prompts/answers and both scoring functions are byte-for-byte unchanged relative to the starting revision; 4/4 baseline and candidate control floors and zero regressions remain mandatory. Original 200-step two-cycle acceptance stays separate.

### Results and next actions

- [Initial Qwen2.5 F16/Q4_K_M lifecycle run 48343997739](https://github.com/fennokw/PODA/actions/runs/48343997739): Q4_K_M rejected at frozen-baseline preflight, 3/4 correct; the answer to the exact-word control was `Hello!` rather than `hello`. No training attempted for that failed control floor. Preserve this result, do not weaken scoring. F16 was still running at this inspection.
- [Architecture and integration CI 48345235687](https://github.com/fennokw/PODA/actions/runs/48345235687) passed at `ab5e19d2170fd6fbba0d388eccf6246481045f0d`: 273 passed, one optional dependency skip. Latest test-only revision [48347278701](https://github.com/fennokw/PODA/actions/runs/48347278701): both jobs success. Local focused lifecycle/runtime suite 13 passed; 113 Brain unit test executions passed, source guard (342 vetted files) and frontend syntax check passed on the locally reproduced tests.
- To qualify a different checkpoint without editing the control suite, pinned Qwen/Qwen3-1.7B at `70d244cc86ccca08cf5af4e1e306ecf908b1ad5e` in the milestone-specific matrix; use its actual non-thinking chat-template prefix in training, matching isolated inference mode. This is a separate qualification experiment, not a retroactive Qwen2.5 pass. [Actual F16 and Q4_K_M lifecycle run 48345235665](https://github.com/fennokw/PODA/actions/runs/48345235665) was queued when inspected. [F16 trainer regression run 48345235641](https://github.com/fennokw/PODA/actions/runs/48345235641) was in progress.
- Remaining gate: inspect complete actual model reports for both quantizations, fix any failures, verify all rollback/isolation flags and original control floors, verify the previously certified numerical trainer remains functional. Do not advance to Milestone 4 on a successful push, mocked tests or queued/in-progress jobs. Full sequential retention is a later milestone. Main remains untouched; overall release remains HOLD.


### Continued qualification (2026-12-09)

- Revision `01d9f87654157a8432f12bf54268906078567c88`: restored verified frozen-prefix release, explicit training-step evidence, validated-checkpoint deadline handling and corrected the second-cycle lesson phrase. [Architecture/integration](https://github.com/fennokw/PODA/actions/runs/48354671418), [desktop](https://github.com/fennokw/PODA/actions/runs/48354671511) and [actual F16 trainer](https://github.com/fennokw/PODA/actions/runs/48354671197) passed. The real F16 trainer executed 200 steps, selected step 200, improved held-out loss from 4.129266858 to 0.062984986 and control loss from 0.533534812 to 0.418455356.
- [Qwen3-1.7B lifecycle run 48354671407](https://github.com/fennokw/PODA/actions/runs/48354671407) failed in both formats. F16 baseline/candidate controls 4/4, target 0/4 to 0/4; eight steps before the validated-checkpoint deadline. Q4_K_M passed baseline controls, but seven steps ended in nonfinite-gradient rejection. Neither is a qualified lifecycle.
- [Qwen2.5 sequential run 48354671244](https://github.com/fennokw/PODA/actions/runs/48354671244): F16 first cycle passed numerical and behavioral gates (target 0/4 to 4/4; controls 4/4 to 4/4; zero control regressions). Second cycle failed retention (prior answers 8/8 to 4/8; new target 0/4 to 0/4). Q4_K_M baseline failed at 3/4, before training. This is evidence for one F16 behavioral cycle, not Milestone 3 rollback or Milestone 14 retention certification.
- Revision `a4633826472f2ad86bb9370e6b09874ce5228f4a`: align training with the actual production/evaluation system prompt and non-thinking chat template where applicable; project the output head only at supervised positions and up to 12 deterministic prefix positions used by the KL regularizer. This changes the training approximation for long prefixes, not the held-out acceptance thresholds. Every assistant target token remains supervised; held-out/control target loss is computed in full. Numerical forward/gradient tests cover selected output positions and the regularizer. [Architecture/integration](https://github.com/fennokw/PODA/actions/runs/48366691535) and [desktop](https://github.com/fennokw/PODA/actions/runs/48366691487) passed. The separate Qwen3-0.6B attempt [48366691560](https://github.com/fennokw/PODA/actions/runs/48366691560) failed F16 baseline (arithmetic 2 rather than 5); Q4_K_M queued when checked. Do not relax the baseline floor.
- Revision `2ef3952f79b54e173ac8d80611c9952d764d1a5d`: version shared literal-copy response policy, quarantine outdated approvals, return to pinned Qwen2.5-1.5B-Instruct for the 200-step lifecycle qualification. General output formatting instructions only; no benchmark-specific answers, retrieved lesson, or other privileged information in the inference comparison. All original 16 questions, expected answers and scoring functions remain unchanged. [Architecture/integration 48367841915](https://github.com/fennokw/PODA/actions/runs/48367841915) passed.
- Diagnostic revision `548a2745b29250ed2af3e6a8b694eb2e26ddc160`: [actual independent CPU baseline and tokenization probe 48368670244](https://github.com/fennokw/PODA/actions/runs/48368670244) passed, [report 16318000203](https://github.com/fennokw/PODA/actions/runs/48368670244/artifacts/16318000203) downloaded and checked. Both F16 and Q4_K_M score 4/4 under the original normalization/scorer. F16 answers 5, hello, a, 7; Q4_K_M answers 5, Hello, a, 7 (existing case-insensitive scoring, not changed). Source and actual llama.cpp token IDs match exactly for two training prompts (119 and 120 tokens) on each format. Source fingerprint e22b149d84618d4085bf35bac9a21a7e50631e9a50a9db7e68da3800d0e51a66; F16 129b9ad1b1e225f7d60baa4c62560faf957fe1819ef52eda7343dd964cbf6999; CPU Q4_K_M ade6c251517c0b76264e2682e4c22e7cdb27165898e065aa486b73b4822d375c. This proves baseline behavior and sampled template parity on CPU, not adapted behavior or Mac rollback. [Architecture/integration 48368669965](https://github.com/fennokw/PODA/actions/runs/48368669965) passed; latest desktop source preflight passed.
- Local focused suite 22 passed, integration 279 passed, Brain unit executions 116 passed; static inventory and source guard passed. Broader local suite: 568 passed, 20 skipped, 1 failed, 8 subtests passed. The sole failure is scanned-PDF OCR with rapidocr/onnxruntime absent in the container; preceding macOS desktop CI passed the packaged regression suite. Local 100k retrieval run timed out; CI completed that gate. No claim that local broad suite fully passed.

### Outstanding actual-model evidence

- [Current F16/Q4_K_M lifecycle matrix 48367841979](https://github.com/fennokw/PODA/actions/runs/48367841979) is the deciding Milestone 3 gate. At inspection both jobs were queued on macOS. [Current independent F16 trainer 48367841933](https://github.com/fennokw/PODA/actions/runs/48367841933) was queued; [full sequential run 48367842361](https://github.com/fennokw/PODA/actions/runs/48367842361) had F16 active and Q4_K_M queued. Earlier experiments are not substitutes for current-policy qualification. 
- Inspect both completed lifecycle reports, including exact checkpoint verification, genuine nonzero learned adapter, numerical loss acceptance, original behavioral improvement/control floors, actual deployment and rollback/isolation flags, immutable base and final deactivation. Recheck trainer regression and source parity. Resolve any failure rather than mark the gate passed on a queued run. Full sequential retention remains explicitly unresolved for Milestone 14.
- No personal profile deployed, no merge to main. Milestone 3 remains IN PROGRESS, milestone 4 must not begin before certification, release HOLD.


### Milestone 3 — PASS (2026-12-09): actual local F16 and Q4_K_M lifecycle

**Scope of certification:** The original Milestone 3 criterion is satisfied for both formats using actual Qwen2.5-1.5B-Instruct numerical training and the pinned llama.cpp b12247 CPU runtime, on isolated Linux CI runners. This is not a simulated model or a mocked adapter. It is not a claim that the current Metal backend or the complete macOS release is qualified. The original macOS workflow remains enabled and must be verified as part of the independently achievable release gates, including a real lifecycle run on the current trainer's conservative device-selection path. Do not treat prior MPS failures as passed.

- Production revision: `c70776874ec18d7abb5e6d02ddd8b66b3b3c491d`. Latest regression revision: `a95e99a44f4ac1e0832a539df9624ecd2b25deca`. Only the inherited-seccomp test fixture differs between them.
- Previous long-context MPS training [48366691465](https://github.com/fennokw/PODA/actions/runs/48366691465), [48366691537](https://github.com/fennokw/PODA/actions/runs/48366691537), and [48367842361](https://github.com/fennokw/PODA/actions/runs/48367842361) failed with nonfinite gradients after lengthy prefix preparation. The earlier virtual Metal runner reported a roughly 5 GB recommended working set. Expanded FP32 parameters plus overhead exceed that budget; this establishes a resource-risk condition, not proof of the exact numerical kernel causing the NaNs. Invalid gradients remain hard failures.
- Add a conservative auto-device guard based on actual safetensors shape metadata and Metal recommended memory, preserving FP32 Qwen training and original loss thresholds. Explicit CPU selection is available; an unavailable or over-budget explicitly requested MPS device is rejected. No changes to default llama.cpp inference.
- Add verified Linux seccomp network-denial isolation for the optional neural worker, checkpoint converter/quantizer and experimental feature worker. macOS retains the existing Seatbelt policy. Linux filter is inherited across exec and descendants, and denies socket creation/connect and alternate network syscall routes; failure to verify means no unsandboxed worker. It is network isolation, not general filesystem confinement. Linux adapter capability requires encrypted storage, installed pinned runtime and verified isolation. No external training service or private data transfer.
- Local real process tests confirmed socket denial for IPv4/IPv6/Unix families in worker and descendants, while local file and PyTorch gradient operations remained possible. Exact source artifact from the regression revision: [16321095170](https://github.com/fennokw/PODA/actions/runs/48375232345/artifacts/16321095170). Local focused suite 27 passed; Brain unit executions 119 passed; local integration groups 133 Brain + 15 project + 134 connector/native/software = 282 passed. A combined local invocation timed out and was rerun in these groups; do not count the timed-out run as a pass. [CI regression 48375232345](https://github.com/fennokw/PODA/actions/runs/48375232345): architecture and integration both passed, integration 280 passed/2 skipped. Source guard 347 files; static inventory no violations within its defined scope.
- **[Completed successful actual CPU lifecycle matrix 48375003951](https://github.com/fennokw/PODA/actions/runs/48375003951)**: both jobs passed on the exact production revision. [F16 artifact 16322091420](https://github.com/fennokw/PODA/actions/runs/48375003951/artifacts/16322091420), [Q4_K_M artifact 16323310979](https://github.com/fennokw/PODA/actions/runs/48375003951/artifacts/16323310979). Both artifacts downloaded and independently verified using the unchanged `adapter_quality.measure`, exact `checkpoint_identity.valid`, original fixture cases, numerical loss inequalities, nonzero factor norms and all rollback flags. Original 16 held-out prompts and answers and scoring functions byte-identical to Milestone 3 starting revision. No benchmark threshold change.

Pinned source: Qwen/Qwen2.5-1.5B-Instruct revision `fb163acb387a011a0cd205b259aa1b253299a05d`; source SHA256 `e22b149d84618d4085bf35bac9a21a7e50631e9a50a9db7e68da3800d0e51a66`. Each run trained actual rank-8 LoRA on the verified original source checkpoint, 8 projections in the last four layers, 200/200 gradient steps, selected step 200, FP32 CPU, same shared response policy v2. Exact GGUF conversion/quantization independently reproduced the installed bytes.

| Actual measured gate | F16 | Q4_K_M |
|---|---:|---:|
| Held-out supervised loss before / after | 3.445060730 / 0.000538326 | 3.445085049 / 0.000538386 |
| Control supervised loss before / after | 0.560020660 / 0.067016326 | 0.560023481 / 0.067024251 |
| B norm | 1.550059494 | 1.550097237 |
| A delta norm | 2.768976817 | 2.769084136 |
| Worker elapsed (seconds) | 323.413 | 266.712 |
| Peak process RSS (Linux KiB) | 8624432 | 9453352 |
| Independent target correct, frozen → adapted | 0/4 → 4/4 | 0/4 → 4/4 |
| Independent control correct, frozen → adapted | 4/4 → 4/4 | 4/4 → 4/4 |
| Control regressions | 0 | 0 |
| Exact checkpoint identity | PASS | PASS |
| Actual foreign-checkpoint rejection | PASS | PASS |
| Actual unselected chat isolation | PASS | PASS |
| Actual rollback to frozen output | PASS | PASS |
| Actual explicit redeployment | PASS | PASS |
| Final deactivation and immutable base | PASS | PASS |

F16 base SHA256 `129b9ad1b1e225f7d60baa4c62560faf957fe1819ef52eda7343dd964cbf6999`; adapter SHA256 `57f753c83fb712a5ebbbcb60cbab81a83f46805db8506d6bf953733a29136138`.
Q4_K_M base SHA256 `ade6c251517c0b76264e2682e4c22e7cdb27165898e065aa486b73b4822d375c`; adapter SHA256 `41735c574d1001fd64f84bd2a39bf7d69b26a6101cbead90ce005078c2d83ce0`.
Converter SHA256 `297502d115010e97b996e20dc9cdcfc90ee293df9b616259e5a646b64f410630`; CPU quantizer SHA256 `d657386b0e484fc92c742e831e673479b68b8bf3c716e11e52542cbbfd75b0fe`, one thread. Both reported actual baseline answer `OrchidStationAccessLabel`, adapted `COBALT`, unselected and rolled-back answer `OrchidStationAccessLabel`. The public synthetic profiles end undeployed. Narrow role qualification does not establish general intelligence or continual retention.

### Explicit remaining release requirements

- [Current macOS lifecycle matrix 48375003738](https://github.com/fennokw/PODA/actions/runs/48375003738) and [F16 trainer 48375003827](https://github.com/fennokw/PODA/actions/runs/48375003827) were queued at inspection; [desktop 48375232146](https://github.com/fennokw/PODA/actions/runs/48375232146) pending. Prior [desktop 48368669944](https://github.com/fennokw/PODA/actions/runs/48368669944) completed successfully on earlier code. Do not count the current queued/pending macOS jobs as passes. Final release gate must resolve any current implementation regression; verify actual Mac CI lifecycle and packaging before release. MPS acceleration on supported hardware, thermal and personal-machine performance remain separate from CPU proof.
- Full two-cycle sequential retention is still unqualified and remains Milestone 14. Generalization, composition and role gates remain Milestone 15. The CPU lifecycle test meets the originally defined Milestone 3 functional criterion without narrowing those later requirements.
- Post-push audit: actual CPU lifecycle and latest regression runs both completed successfully, original cases/scoring preserved, no personal profile deployment, no merge to main. Proceed to Milestone 4. Overall release HOLD.


## Milestone 4 — PASS (2026-12-09): unified chat/context/routing

Start: `7e744d7125267ba9f1989afe4bb98af114017120`. Certified implementation: `9162c0c846cf92a3a12176b10298870a4b4a446c`.

### Implemented and audited

- Consolidated chat capability and action intent, tool-task detection, standalone/compound mail routing, workspace decisions and web planning/recovery into `brain/routing.py`. The old gate and input interfaces delegate to the same policy; capability/authorization checks remain independent. A frozen request route is consumed by chat and the planner, and model selection consumes its effective query rather than selecting a different historical task.
- Brain context owns historical objective selection/resume and validated reference selection. Clear independent requests override unrelated model classification; temporal objective selection is bounded; competing goals remain unresolved. The planner rejects an unresolved target and a request inconsistent with its route. Historical evidence is not authority to execute.
- Removed independently selected last-mail-search context. A historical follow-up can inherit only a same-stream, successful claimed dispatch bound to the selected user event; its arguments must hash to the original dispatch. Conflicting accounts/scopes and changed or redacted arguments fail closed. No unrelated intervening message or cross-chat search can revive the old scope.
- Removed independent recent workspace-file, diagram, previous-reply-export and attachment-retry lookups from the chat router. Those operations use canonical same-chat event evidence and explicit filename selection. A planner cannot replace a resolved sandbox filename with another. Ambiguous file requests stop before tools or a new active objective are created. An explicit retry of a same-chat attachment still works when long-term recall is disabled; this does not enable cross-chat recall.
- The response prompt's compatibility path now uses the same Brain resolver; the planner's redundant historical coding-lessons selector was removed. Explicit plugin restrictions and existing connector, filesystem, native and approval gates remain intact.
- Added six routing unit tests and three end-to-end routing tests, including a claimed and successfully completed mail tool dispatch using an isolated provider fixture, account/argument integrity, intervening-chat scope, exact workspace selection, capability-only routing and ambiguous-file refusal. Expanded the required integration workflow to include chat tools/inputs, work discussions, contextual mail search, capability gate, context recovery, resumable chat and daily scheduling.

### Exact-revision evidence

- [Architecture and integration CI 48406631893](https://github.com/fennokw/PODA/actions/runs/48406631893) completed successfully on the certified implementation. Integration: **355 passed, 2 skipped, 0 failures**, 33.46 seconds. Architecture: 125 Brain unit tests run (2 skipped because optional numerical training dependencies are not installed), plus 10 native routing, 3 semantic selection, and 5 verification provider tests. Compile, source guard, frontend syntax, execution inventory (zero reported violations), and the large-profile retrieval benchmark passed.
- Downloaded the reproducible source artifact for `9162c0c846cf92a3a12176b10298870a4b4a446c` and independently ran 40 focused routing/chat/work-discussion tests locally: all passed. The attempted complete local integration invocation hit the execution container's time limit; it is not counted as a completed test run. Completed CI is the full-suite evidence.
- Earlier failures were repaired, not waived: the new fixture initially omitted a Resolution field; the broader tests exposed a regression in same-chat attachment retry with long-term memory disabled. The corrected retry passed on the final revision.
- Full native execution migration, provider authorization/dispatch integration, other non-chat entry points, actual-model semantic/reference qualification, sequential retention and release validation remain their own milestones. These tests use deterministic model substitutes and isolated provider fixtures where appropriate; they do not prove actual LLM semantic accuracy or live external account execution.

### Outstanding platform qualification

- [Mac lifecycle matrix 48375003738](https://github.com/fennokw/PODA/actions/runs/48375003738): the Q4_K_M job completed successfully; the F16 job was cancelled and is not certified. Current final-revision [desktop CI 48406631872](https://github.com/fennokw/PODA/actions/runs/48406631872) has not yet completed at this audit. These remain outstanding release requirements; do not infer a Mac F16 or complete packaging pass from the CPU lifecycle or Linux integration gates.
- Overall release remains HOLD. Next: Milestone 5. `main` remains untouched.


## Milestone 5 — PASS (2026-12-09): canonical connector execution

Start: `373f62fce899d3a5a8a5532cf68bd69804b1ca4d`. Certified implementation: `4b567de8822663a93c694a850b49b15ecb563a6d`.

### Implementation and audit

- Calendar creation, editing, archiving and Notion default-field completion now claim typed cognitive provider receipts before mutation. A registered handler must match its exact approved parent, normalized arguments and pinned calendar destination; direct UI commands explicitly claim their own scope. Nested Notion implementations inherit the claim. Local calendar commits are re-read; Google write verification checks exact event identity and deletion readback.
- Notion mapped proposals, generic page writes, connection-write probes, and project/Canvas task mirrors route through one-use provider claims. Durable wire records bind provider, method, path and payload hashes before dispatch. Raw Notion and Google Calendar writes refuse unclaimed requests; exact page/source identity and independent write grants are rechecked. Notion mutations are not automatically retried after uncertain network/provider errors. Setup probes use separate typed create and archive receipts, verify exact readback, and do not transfer verification to a newly selected source.
- Native Mail/Outlook and Gmail mutations require an exact live parent or direct UI claim, including at their raw mutation entry. Account identity, permission, message/mailbox identity, action and materialized recipient/body are checked; Gmail reply recipients use actual headers instead of masked addresses. IMAP identities carry UIDVALIDITY, so old or unversioned UIDs cannot silently act on replacement messages. IMAP fallback moves require UIDPLUS and use targeted UID EXPUNGE, never global EXPUNGE. Native draft verification no longer substitutes an unrelated subject match; incomplete identity/acceptance is not a verified draft.
- Messaging tools inherit the approved parent scope, including original body, exact provider and conversation. Daily delivery, remote commands, monitors and notifications use one-shot delegated occurrence claims and independently rechecked grants. Raw Apple and GroupMe sends refuse unclaimed calls. Unverified Apple submission is explicitly distinct from provider acceptance with an identifier; a parent tool cannot report success if a claimed child effect remains uncertain. Existing independent read grants and egress controls are retained.
- Expanded the static execution inventory to flag raw Notion, mail and messaging mutation entry points outside reviewed boundaries. Added adversarial tests for raw calls, wrong provider/page/conversation, expired Gmail message identity, one-shot wire consumption and duplicate delegated delivery. Preserved project and mail bulk behavior with claimed child receipts.
- Repaired an earlier full-desktop regression: memory pairing no longer falls back to an unrelated session, and legacy pairing maintains separate per-session candidates. Added a cross-session test. Isolated the existing global memory-coverage assertions into their own clean-profile test process in both CI suites; all original assertions and tests still run. Reserve the SQLite writer before message insert/FTS trigger compilation to address an observed intermittent first-write race. Historical already-mispaired legacy data repair and complete migration validation remain Milestones 12/18.

### Exact-revision evidence

- [Architecture and integration CI 48413526528](https://github.com/fennokw/PODA/actions/runs/48413526528) completed successfully on the certified implementation: **399 passed, 2 skipped, 0 failed** in the main integration invocation; **8 passed, 0 failed** in the independent memory-pairing invocation. Architecture and static inventory passed (zero reported violations). Tests include the original required suite plus calendar-provider, messaging, Notion calendar, and memory-pairing regressions.
- Independent local reproduction from the exact CI source archive: 54 email/bulk/calendar/messaging tests passed; 76 mapped Notion/project/calendar tests passed. Five consecutive clean-profile runs of all eight memory-pairing tests passed after the FTS writer fix. These overlap with CI and are not additional unique test totals. A combined local invocation timed out; no success is claimed for that invocation. Earlier CI failures in messaging expectations and mixed-profile global memory assertions were corrected and rerun, not waived.
- [Earlier macOS build 48409911907](https://github.com/fennokw/PODA/actions/runs/48409911907) failed its full regression suite on the pre-fix standalone-reply pairing defect. The current code addresses it and passes the isolated regression gate. [Final-revision macOS workflow 48413526394](https://github.com/fennokw/PODA/actions/runs/48413526394) was pending when inspected; do not claim a current full desktop pass. Mac F16 adapter lifecycle also remains outstanding. These are mandatory release gates.
- No real personal mail, calendar, Notion, or messaging accounts were connected or mutated for these tests. Provider fixtures exercise the application boundary, not actual external account delivery or OS Automation permission. Static inventory covers its explicitly enumerated call patterns, not arbitrary dynamic execution.
- This milestone certifies connector execution scope and regression coverage, not universal end-state verification. Full objective outcome/recovery and independently verified delivery, participant/readback semantics and uncertain-write recovery remain Milestone 10; GitHub/plugins/local/native execution remain Milestone 6; full unattended/project/voice entry-point integration remains Milestone 7. Overall release HOLD. Next: Milestone 6. `main` remains untouched.


## Milestone 6 — PASS (2026-12-09)

Starting revision: `292edb31887ff889712b3d99b23f4fb7b09d0ace` (Milestone 5 certification).

Certified **code baseline**: `b6760a45efe7b8512c5713ffb6dfdb527e5e970a`. Certification changes this tracker only; no implementation is substituted for the tested revision. Twelve implementation/fix commits, 32 changed files relative to the starting revision. Main remains untouched.

### Implementation and completion audit

| Boundary | Delivered and tested |
|---|---|
| Native computer use | Exact active session, owner, window, PID, epoch, approved input and observation bindings; raw launch/action/point and sensitive observation transport fail closed. Existing independent supervised desktop grants remain required. A submitted UI action is not marked as a verified end state. VirtualDJ load/play stages have exact individual wire claims; actual playback and advancing playhead are independently checked. Legacy Accessibility actions and scripts inherit the registered handler. |
| Filesystem and workspace | Live one-use cognitive handler binding for file write/edit/move/trash; materialized file effects durably claimed before execution; move/trash readback checks identity; exact-file backup stays private. Workspace uploads and rendered attachments use exact hashes, direct UI or artifact scope, one-use receipts and byte readback; edits retain expected SHA checks. Existing folder and execution grants remain independent. |
| Code and repository | Registered Python, test and npm execution plus Git worktree and state calls; exact reviewed command, work directory and timeout; raw process runner denied without the corresponding live parent and effect claim. Exit code is process-level evidence, not proof of arbitrary downstream task success; mutating timeout is unverified. |
| Software and plugins | Explicit software lifecycle and discovery claims, no passive executable discovery/help invocation, actual dedicated-venv executable verification for installation/removal, live grant/executable fingerprint/environment recheck before commands, fail closed on revocation. Selected plugin becomes a durable cognitive scope and is rechecked at proposal/dispatch. Existing explicit trust in installed third-party add-ons is retained; this does not claim an OS sandbox for arbitrary add-on code. |
| GitHub | Exact repository grant and reviewed arguments; separate one-use tree, commit, ref and draft PR wire receipts, lower HTTP transport fence and verified tree/commit/ref/PR identity. Verify changed content and unchanged unrelated leaves, pinned parent/base revision, and exact draft PR. Uncertain writes are not replayed. |
| Regression recovery | Repaired legacy tests that invoked raw messaging, GitHub, filesystem, software or native effects rather than the authorized path; preserved their independent permission and outcome assertions. Fixed fixture-only missing imports and mocks. No original acceptance thresholds reduced, no user data or connected personal accounts accessed. |

### Reproducible evidence on the exact code baseline

- [Architecture and integration CI 48443619210](https://github.com/fennokw/PODA/actions/runs/48443619210): both jobs completed **success**. Architecture compiled source, checked release guard, 125 Brain unit test executions (2 skipped), 10 native-routing, static inventory, 3 semantic-selection and 5 verification-provider tests; retrieval benchmark passed. Integration **450 passed, 2 skipped**, followed by **8 passed** in the clean memory-pairing profile. SQLCipher availability and source execution inventory passed.
- Independently downloaded the exact CI source archive and ran focused Linux suites: **137 passed, 1 skipped** in three disjoint test groups (26 software/workspace/OpenJarvis/export, 52 GitHub/chat/filesystem/routing, 59 native/public-hardening). Static audit: 49 candidate entries, zero violations under the defined rules. These counts overlap CI; do not add them as unique tests. Synthetic fixtures verify authorization, process outcomes and readback logic; they are not live account operations.
- Earlier macOS run [48441785374](https://github.com/fennokw/PODA/actions/runs/48441785374) successfully packaged/launched and passed all five packaged-backend smoke tests; the subsequent full regression run found two older raw-call fixtures. Both were corrected and independently reproduced on the final code (12 tests passed in their suites), and are now included in the successful Linux integration gate. The latest macOS run [48443619206](https://github.com/fennokw/PODA/actions/runs/48443619206) was pending at certification; do not claim a full current macOS packaging/regression pass.

### Scope and next step

Milestone 6 acceptance is met for the audited application execution boundaries and automated regression gates; no known remaining bypass in the reviewed paths. This is not a proof of every possible in-process malicious Python call, third-party executable safety, physical device interaction, unfamiliar-app generalization, or arbitrary objective outcome verification. Actual-model generic computer use remains Milestone 11, generalized outcome/recovery remains Milestone 10, and full final-revision macOS packaging and release acceptance remain Milestone 20. Earlier F16/Mac release conditions remain applicable. Overall release remains HOLD.

Proceed with Milestone 7: audit and unify daily automations, projects, voice and other remaining cognitive entry points while preserving separate unattended permissions. Implement/test/fix/push/audit in one continuation until its acceptance criteria are satisfied; do not mark that milestone complete on this certification alone.


## Milestone 7 — PASS (2026-12-09/10 UTC)

Starting revision: `e73104a0255ba85c205ee04c5dbae4bfc086dbfa` (Milestone 6 certification).

Certified **code baseline**: `589d35bdd74c11e0deaa2b6a662c08149d360e58`. Seven implementation/fix commits and 27 changed files relative to the starting revision. This certification changes only the tracker. No merge or deployment.

### Implementation and completion audit

| Boundary | Delivered and tested |
|---|---|
| Daily automation | Running slot, exact schedule revision, prompt, session and selected account set bind the unattended occurrence. Separate live schedule grants remain required; recheck them at dispatch and materialized handler/wire effect. No direct UI authority or interactive proposal may be created by an unattended planner. A claimed mutation cannot execute twice. |
| Remote/monitored messaging | Original sender authentication and independent conversation read/write grants retained. Exact persisted configuration, revision, provider, conversation and claimed cursor bind each message occurrence. Remote and monitor planners consume one Brain resolution, route and model selection. Remote single-write limit and monitor scoped multi-event behavior are enforced at dispatch. |
| Recovery and delivery | Exact completed mutation checkpoint must refer to its original durable occurrence claim; no new/repeated uncertain writes on recovery. Generation completion, exact persisted response, active schedule revision and one-use completion reservation precede outbound delivery and local notifications. Live grants are rechecked per message chunk. Submitted but unverified notification/delivery is not represented as verified end-state completion. |
| Projects and workload | Exact schedule/workload/task/checklist records use typed provider or live reviewed parent claims; raw record mutation helpers reject missing claims; normalized committed record readback. Explicit project task/checklist chat commands consume the current resolved request, exact target and revision, not a separate direct execution fallback; no command dispatch from plugin/continuation/practice contexts. Stale checklist rejection rolls back before receipt closure. Workload analysis uses the shared resolver and model selector and remains read-only. Explicit typed administrative UI editing remains separate from model inference; connector schedule mirrors retain their provider authorization. |
| Voice | Explicit local speech/transcription receipt; exact input hash, installed binary/model binding and transcript output readback. No transcript auto-execution or unsolicited Brain history retention. Speech process exit is not evidence that a user heard it. |
| Audit | Expanded static guard for trusted unattended entry points and project confirmations. Six new integration tests exercise actual dispatcher claims with synthetic local records/calendar and controlled provider/voice fixtures: missing/forged authority, scoped writes, live revocation, replay, one-shot notification, exact checkpoint recovery, raw-helper denial and transcript readback. Existing automation, project, work-discussion, connector, learning and voice tests remain enabled. |

### Exact-revision verification

- [Linux architecture/integration 48467918132](https://github.com/fennokw/PODA/actions/runs/48467918132) completed **success** in both jobs: **486 passed, 2 skipped, 0 failed** in the main integration invocation and **8 passed** in the independent memory-pairing invocation. SQLCipher and static inventory passed; 47 reviewed candidate entries, zero reported violations. Architecture: 355 vetted source files, 125 Brain unit test executions (2 skipped), 10 native-routing, 3 semantic-selection and 5 verification-provider tests; compilation, JavaScript syntax and 100k-node synthetic retrieval benchmark passed.
- [macOS desktop 48467918140](https://github.com/fennokw/PODA/actions/runs/48467918140) completed **success**: source preflight, native Swift compile/smoke, signed app packaging/launch, **5 packaged-backend smoke tests passed**, **598 Python tests passed, 19 skipped, 0 failed, 8 subtests passed**, separate **8 memory-pairing tests passed**, JavaScript regression stage passed, and **1 managed native Hindsight test passed (6 deselected)**. Uploaded the Apple Silicon build artifact. The previous Milestone 6 exact-revision macOS workflow [48443619206](https://github.com/fennokw/PODA/actions/runs/48443619206) also completed successfully.
- Independent local reproduction directly from the final CI source archive: **93 focused tests passed**; 8 memory-pairing and 1 static-inventory test passed separately. A full local invocation returned **596 passed, 20 skipped, 1 failed, 8 subtests passed**: scanned-PDF OCR could not recognize text because this container lacks required RapidOCR/ONNX Runtime packages; installation was unavailable from its package index. No test was removed or waived. The provisioned macOS full suite passed that OCR regression and all other non-skipped tests. Counts overlap; do not sum them as unique tests.
- Earlier stale-checklist transaction failure was diagnosed and fixed before final verification; two initial adversarial fixture failures were corrected to use an independent UI thread and the actual pinned calendar binding. No permission requirement was relaxed to pass tests.

### Scope and next step

Milestone 7 acceptance is met for the reviewed application entry points, independent unattended permissions and automated regressions. Tests use isolated synthetic data and provider/process fixtures where appropriate; no personal account, real message delivery, audible output or physical-user Mac validation is claimed. The static inventory is not a proof against arbitrary dynamic Python execution. No changes to `main`; overall release remains HOLD. Live F16/Mac adapter qualification, actual-model generalization, generalized planning/outcome verification, full release acceptance and other later milestones remain independently required.

Proceed with **Milestone 8: Persistent generalized planning**. Complex requests must produce durable objectives, subgoals and actionable dependencies through the unified Brain. Continue implementation, testing, fixes, push and audit through the complete milestone, not a partial push.


## Milestone 8 — PASS (2026-12-10 EST / 2026-12-11 UTC)

Starting revision: `b12a1c9bab371ee80f4cbd1752e31ee88b91198f` (Milestone 7 certification).

Certified **code baseline**: `29eaf69348d67cf9468aedee8b1b5a457d60311b`. Five implementation/repair commits and 12 changed files relative to the starting revision. This certification changes only the tracker. No merge or deployment.

### Implementation and completion audit

| Requirement | Delivered and tested |
|---|---|
| Persistent objectives and subgoals | The existing canonical Brain objective is the parent of a durable, source-linked, revisioned semantic outline and exact planned-action graph. Model outlines are bounded, validated DAGs with observable criteria and tool-scope checks; invalid IDs, cycles, dependencies and provenance are rejected. Concrete fallback projects actual action checkpoints and leaves an explicit outstanding-review node rather than inventing complete semantic decomposition. |
| Actionable dependencies | Canonical proposals materialize exact argument hashes, ordinal dependencies and subgoal bindings. Claiming is one-use, transactional, and checked at dispatch against the objective, revision, exact reviewed next action and observed prerequisites. Read-after-write operations wait for preceding reviewed effects; dependencies extend across observed continuations. Existing tool grants, confirmation, plugin, unattended and native controls are independent. |
| Persistence and continuity | Durable graph survives database reopen and idempotent migration. A fresh compatible conversation can resume an observed, safe objective without replaying old executable arguments or approvals; uncertain and native targets retain their fresh-observation fences. Corrections invalidate earlier pending proposals. Source retirement removes derived plan data and invalidates stale approval revisions. |
| Evidence and completion | Actual receipt identity, exact dispatch binding and observed outcome determine action state. Claimed missing or uncertain effects are not fresh actions; replay across revised outlines is fenced. A pending semantic subgoal prevents automatic verified completion. A successful action receipt is operation evidence, not proof of the whole deliverable. |
| Integration | Existing planner, orchestrator, objective resolver, proposal, progress and Brain inspector consume the same graph. The normal chat endpoint exposes concrete fallback and durable dependencies; the local-calendar-to-workload integration exercises real cross-domain dispatch and readback. No separate cognitive planner was introduced. |

### Exact-revision verification

- [Linux architecture/integration 48681654789](https://github.com/fennokw/PODA/actions/runs/48681654789): both jobs completed **success**. **504 passed, 2 skipped, 0 failed** in the integration invocation; **8 passed** in a separate clean memory-pairing invocation. Architecture preflight vetted 358 source files; 138 unit executions, 10 native-routing tests, 3 semantic-selection tests and 5 verification-provider tests passed their gates. SQLCipher, indexed recall benchmark and static execution inventory passed.
- [macOS desktop 48681654850](https://github.com/fennokw/PODA/actions/runs/48681654850): both jobs completed **success**. Source preflight, native Swift compile/smoke, signed app packaging/launch, **5 packaged-backend smoke tests**, **616 Python tests passed, 19 skipped, 0 failed, 8 subtests passed**, independent **8 memory-pairing tests**, JavaScript regressions and **1 managed Hindsight test passed (6 deselected)**. Apple Silicon artifact uploaded (16473152420).
- Independent reproduction from the exact CI source archive: **183 passed, 1 skipped** across Brain, resumable chat, context recovery and daily scheduling; **86 passed** in focused planning, execution, frontend and chat tests; **8 passed** in the independent memory-pairing invocation. The locally tested copy matched the final archive byte-for-byte, excluding generated test caches. Static inventory: 47 entries, zero violations under its defined rules. These runs overlap; do not sum counts as unique tests.
- Earlier failures (malformed fixture, test import, runtime dependency in architecture preflight, and frontend em-dash rule) were corrected. The last code commit changes frontend copy only and the full final-revision gates were rerun. No test or permission requirement was removed to obtain a pass.

### Scope and next step

Milestone 8 acceptance is met for the implemented persistent planning architecture and automated regression gates. Model output in integration fixtures is controlled; this is not evidence of arbitrary actual-model decomposition quality. The fallback intentionally leaves unresolved requirements explicit rather than certifying a complete plan. Cross-objective autonomous prioritization, resource arbitration and bounded replanning are Milestone 9; generalized end-state verification and recovery are Milestone 10. Actual-model generic computer use and final physical Mac/live account validation remain later acceptance requirements. Overall release remains HOLD.

Proceed with **Milestone 9: Autonomous progression**. Implement, test, repair, push and audit through the complete milestone, preserving the reviewed execution boundary.


## Milestone 9 — PASS (2026-12-10 EST / 2026-12-11 UTC)

Starting revision: `90ae2e86ef82d064883607653f5ab489cdcffab3` (Milestone 8 certification).

Certified **code baseline**: `c703c2add6c2d84cc0f4af3b662b1d035b9536ec`. Three implementation/repair commits and 13 changed files relative to the starting revision. This certification changes only the tracker. No merge or deployment.

### Implementation and completion audit

| Requirement | Delivered and tested |
|---|---|
| Unified autonomous progression | Reviewed plan execution, scheduled readback and opt-in replanning share a durable objective-aware admission queue and two independently running workers. Due time, urgent deadlines, bounded priority aging, deterministic tie-breakers and completed dependencies control admission. The same canonical Brain objective, proposal, dispatch and receipt contracts remain authoritative. |
| Resource arbitration | Atomic per-objective and domain reservations, leased worker identity and ordered existing resource locks allow independent work to progress concurrently while serializing conflicting domains. Interactive proposal admission and scheduled admission cannot consume a competing approval; busy resources do not spend retry attempts. Runtime tests execute actual isolated filesystem and local calendar operations on separate threads and assert same-resource exclusion, later progression and no residual lease. |
| Bounded replanning | Explicit opt-in, retained user source, objective revision, due time, deadline, interval and attempt budget constrain draft generation. The unified resolver, model selection and persisted graph/receipt evidence produce a fresh exact reviewable proposal. Draft identity and pending proposal bind atomically; draft workers cannot dispatch tools or grant access, and master/delegated/automatic approval cannot execute a fresh draft. Existing reviewed scheduled batches retain their separate exact consent. |
| Failure and interruption | Startup reconciles interrupted plans and reservations, preserves retry budgets and permits only bounded fresh reads/drafts. Interrupted or uncertain mutations are never blindly repeated; uncertainty restricts replanning to inspection. Exact failed-read or never-dispatched-step replacements retain historical receipts and require a new successful observed effect. Cancellation between reviewed operations prevents the next effect; cancellation during inference prevents a new draft. Source retirement, revision change, deadline and lease expiry fence stale work. |
| Integration | Existing scheduler, plan executor, interactive proposal admission, provider dispatch, planning graph and progress reconciliation consume the new policy. Objective inspector exposes draft scheduling, status, cancellation and individual review; queue API exposes work/reservations without worker tokens. No second planner or separate execution authorization was introduced. |
| Completion discipline | Scheduling or a successful operation receipt does not establish completed objective state. Independent typed verification remains required; unresolved requirements and uncertain effects remain explicit. Existing native, destructive, plugin, provider and unattended authorization boundaries remain in force. |

### Exact-revision verification

- [Linux architecture/integration 48685438129](https://github.com/fennokw/PODA/actions/runs/48685438129): both jobs completed **success**. **523 passed, 2 skipped, 0 failed** in the main integration invocation; independent **8 memory-pairing tests passed**. Architecture vetted 361 source files; 150 Brain unit test executions (2 skipped), 10 native-routing, 3 semantic-selection and 5 verification-provider tests passed their gates. SQLCipher availability, compilation, JavaScript syntax, 100k-node indexed recall and static execution inventory passed.
- [macOS desktop 48685438081](https://github.com/fennokw/PODA/actions/runs/48685438081): both jobs completed **success**. Native Swift compile/smoke, signed Apple Silicon application packaging/launch, **5 packaged-backend smoke tests passed**, **635 Python tests passed, 19 skipped, 0 failed, 8 subtests passed**, separate **8 memory-pairing tests passed**, JavaScript regressions and **1 managed Hindsight test passed (6 deselected)**. Apple Silicon artifact uploaded (16475260916).
- Independent local reproduction from the exact CI archive: all 330 compared source/test/tool files matched the tested copy byte-for-byte; **19 progression test executions passed**, broader **270 passed, 1 skipped**, **8 memory-pairing tests passed**, and 8 desktop/chat recovery JavaScript tests passed. Five repeated runtime progression-suite invocations each passed all 7 tests. Direct HTTP smoke verified consent rejection, schedule creation, queue visibility, objective display and cancellation. Static inventory: 47 reviewed entries, zero violations under its defined rules.
- A separate real encrypted-profile migration smoke created a queued reviewed plan on the Step 8 code baseline, opened the same isolated profile on the final Step 9 code, dispatched the actual file operation, persisted its receipt and released the reservation. A three-process restart smoke preserved the two-attempt draft budget and blocked the exhausted job without producing a proposal or dispatch. No personal profile or external account was used.
- Full local invocation: **633 passed, 20 skipped, 1 failed, 8 subtests passed**. Scanned-PDF OCR failed identically on the unchanged Step 8 baseline because this Linux container lacks RapidOCR/ONNX Runtime; the OCR source is unchanged. The provisioned macOS final full suite passed. No tests were removed or waived. Counts overlap; do not sum them as unique tests.
- An initial concurrent test exposed a transient resource-contention return; the fixture was corrected to exercise bounded re-admission without consuming a scheduled attempt. Actual concurrent operations, ordering, exclusion and receipts remained asserted. Additional post-push audits repaired admission races, restart recovery and failed-read replacement before the final exact-revision gates. No authorization requirement was relaxed.

### Scope and next step

Milestone 9 acceptance is met for implemented persistent progression and automated regression gates. Resource reservations are conservative by domain, with two scheduled workers. New replans remain drafts requiring fresh exact review; this is an intentional preservation of existing authorization rather than blanket autonomous mutation authority. Native/unsupported operations require fresh interactive access. Tests exercise real isolated local effects and controlled model replies; arbitrary actual-model planning quality, live personal-account operation and physical-user Mac validation are not claimed. Generalized end-state verification, recovery from uncertain effects and the remaining milestones remain independently required. Overall release remains HOLD.

Proceed with **Milestone 10: Outcome verification and recovery**. Continue implementation, test, repair, push and audit through the full milestone.


## Milestone 10 — PASS (2026-12-11 EST / UTC)

Starting revision: `0be08c18a99b94d42acab64bd83cfb14c0c85229` (Milestone 9 certification).

Certified **code baseline**: `8c731cf776b43e6ab391ee23dfec8dbda9a1c22e`. Three implementation and repair commits across 22 changed files relative to the starting revision. This certification changes only the tracker. No merge or deployment.

### Implementation and completion audit

| Requirement | Delivered and tested |
|---|---|
| Valid end-state evidence | Durable typed comparison proofs bind exact readback criteria, receipt, objective revision, comparison digest, match result and verification batch. Successful receipt strings or manually linked receipts cannot independently certify completion. Multi-condition objectives require one fresh reviewed readback batch; unresolved semantic subgoals and recovery effects block automated completion. Native terminal observations require trusted typed results for the exact window identity or verified track/playhead. |
| Freshness and authorization | Actual dispatch claims are sequenced, with persistent objective and resource-domain mutation watermarks. A later conflicting write invalidates an uncommitted observation, including if its receipt is removed. Deleting supporting evidence reopens verified completion. Pinned objective revisions fence stale planning, readback, proposal creation and approval. Historical proposal reconciliation cannot block or pause a newer user revision. |
| Recovery and replay | Persist mutation intent before effect; materialized file hashes are bound to actual approved writes, and exact file readback mismatches cannot be reported as successful. Lost responses and interrupted effects retain their original receipts and unresolved recovery state. Explicit bounded read-only inspection compares supported stable targets, including file bytes, calendar identity/state, mail flags and workload fields. An exact match reconciles observed state without rewriting historical receipts or permitting replay of the original operation; a mismatch, unavailable observation or unsupported target remains uncertain. Manual review is separately recorded and does not establish verified completion. |
| Objective continuation | Explicit resume after supported reconciled effects can create a fresh plan, not restore a stale approval. Autonomous replanning consumes the same recovery evidence and remains inspection-only while uncertainty persists. Native no-input recovery may advance the pinned resolution only for its exact recorded internal block after existing driver checks; a competing user revision stops recovery. No new mutation authority is introduced. |
| UI and integration | Brain objective inspector displays recovery cases, exact readback descriptors, comparison history, review actions and verified versus user-recorded completion basis. Local API enforces explicit consent, revision checks, exact inspection target and bounded attempts. Legacy unresolved effects are migrated conservatively; restart retains uncertain state. |

### Exact-revision verification

- [Linux architecture/integration 48718760148](https://github.com/fennokw/PODA/actions/runs/48718760148): both jobs completed **success**. **531 passed, 2 skipped, 0 failed** in the main integration invocation; separate **8 memory-pairing tests passed**. Architecture vetted 363 source files; 150 Brain unit test executions (2 skipped), 10 native-routing, 3 semantic-selection and 5 provider-verification test executions passed their gates. Compilation, SQLCipher availability, static execution inventory (zero violations), JavaScript syntax and the 100k-node indexed recall benchmark passed.
- [macOS desktop 48718760171](https://github.com/fennokw/PODA/actions/runs/48718760171): both jobs completed **success**. Source-preflight, native Swift compilation/smoke, signed Apple Silicon packaging/launch, **5 packaged-backend smoke tests passed**, **643 Python tests passed, 19 skipped, 0 failed, 8 subtests passed**, separate **8 memory-pairing tests passed**, JavaScript regression stage passed, and **1 managed Hindsight test passed (6 deselected)**. Apple Silicon artifact uploaded (16489511778).
- Independent local reproduction: 332 compared source, test and tool files matched the exact CI archive byte-for-byte. Eight new targeted recovery/evidence tests passed; 150 local architecture unit executions passed. All five native preflight regressions exposed by the intermediate CI passed after repair. Separate local smoke tests passed for a mocked mail provider and a competing user revision during native no-input recovery. The latter two smoke tests were run independently, not added to the CI count.
- Actual isolated encrypted Step 9 profile upgrade: preserved file bytes, original failed receipt, unresolved effect and exact replay fence. The legacy sandbox effect remained manual-review-only rather than guessing transformed bytes; repeated initialization preserved one case. SQLCipher integrity and foreign-key checks passed. No personal profile or live account accessed.
- Full local invocation: **649 passed, 20 skipped, 1 failed, 8 subtests passed**. The scanned-PDF OCR failure reproduced on the unchanged Step 9 baseline in this container, which lacks RapidOCR/ONNX Runtime; the provisioned final macOS suite passed it. Separate local memory-pairing invocation: 8 passed. Eight local desktop/chat recovery JavaScript tests passed; the calendar frontend test could not load locally because `jsdom` is unavailable. The provisioned macOS JavaScript stage passed. No tests removed or waived; counts overlap, not unique totals.
- Intermediate integration failures were repaired before certification: the native recovery revision conflict was resolved by recording the exact internal failed-dispatch block, not bypassing revision checks. Tests distinguish matched readback from uncertain effects and preserve original receipt/replay assertions.

### Scope and next step

Milestone 10 acceptance is met for the reviewed implementation and automated regression gates. Readback is a comparison of observable state, not proof of causation or a cross-service atomic transaction. Unsupported or ambiguous effects (including legacy transformed writes with no trustworthy materialized identity) require manual inspection. No blanket autonomous retry was introduced. Native and external provider grants remain independent. Actual-model generalized reference resolution, unfamiliar-app performance, live-account and physical-user Mac validation remain later requirements. The original standalone specification was not available in the retrieved project sources during this continuation; the repository milestone tracker and existing implementation defined this milestone's reviewed acceptance criteria. Overall release remains HOLD.

Proceed with **Milestone 11: Context and generic computer use**. Continue implementation, test, repair, push and audit through the full milestone.

## Milestone 11 — PASS (2026-12-11)

Starting code revision: `8c731cf776b43e6ab391ee23dfec8dbda9a1c22e` (Milestone 10).

Certified **code and qualification baseline**: `8bfac3514f679e14e63e66cad87e2522b69c46df`. This certification changes documentation only. No merge, adapter deployment, or access to personal data.

### Implementation and completion audit

| Requirement | Delivered and verified |
|---|---|
| Canonical reference resolution | The shared Brain resolver supplies bounded retained cross-stream user candidates; the actual local classifier selects only numbered canonical evidence and classifies intent separately. Historical text supplies identity evidence, not executable instructions or authority. Literal requests and ambiguous references preserve existing deterministic controls. |
| Implicit objective continuation | A local classification of outstanding work can resolve a unique linked persistent objective across streams. It does not restore an old proposal or approval. Independent advice, deleted records, disabled memory, and ambiguous app identity are covered by qualification cases. |
| Generic native control | Fresh exact application, PID and window observations flow through the Brain-native planner. Unfamiliar accessibility and graphical fixtures exercised real local inference, reviewed connection and action proposals, scoped input, fresh observations and factual terminal responses; no duplicate input. No fixture/app-name routing shortcuts in the generic planner or name resolver. Existing optional explicit provider adapters remain separate. |
| Qualification integrity | The original 20-case corpus incorrectly reused subsequent gold records as distractors; its 9/20 exact-record result had 11 selections of duplicate records for the correct application. The repaired corpus uses 20 unique gold identities and 20 distinct semantically related distractors with unique task descriptions. Exact evidence-ID matching, actual-model-call requirements, the 95% accuracy floor and zero-wrong-target gate are unchanged. Abstentions remain misses. |

### Exact-revision verification

- [Actual local model qualification 48870161952](https://github.com/fennokw/PODA/actions/runs/48870161952), job 150284169844: **success**, all **8 qualification groups passed** on the certified SHA. Pinned Qwen3-VL-4B-Instruct Q4_K_M with local llama.cpp CPU inference and verified model/runtime downloads; disposable encrypted synthetic profile, no inference stubs.
- **20/20 (100%)** exact historical event and application identities, **0 wrong targets**, **0 abstentions**, two actual model calls per benchmark case. Minimum required: 19/20 (95%), zero wrong targets. All five additional context/ambiguity/privacy/objective cases passed.
- Unfamiliar Aster Bench AX fixture: one authorized Diagnostics input, fresh observation `Calibration status: READY`, no repeated action. Unfamiliar Copper Console graphical fixture: one authorized background point input, actual screenshots and fresh observation `Inspection complete`, no foreground fallback or repeated action. Independent fixture transport rejected unexpected target, window, operation, coordinates or action order. Neither generic factual response was accepted as sufficient typed evidence to seal the persistent objective; both objective states remained active, as required by the verification boundary. The fixture OS transport is simulated; the local models, planner, authorization/dispatch path and encrypted profile are real.
- Qualification report artifact 16567977769 (ZIP SHA-256 `304bcaf9053f75b2cd7e28e183364f168a3cd6dd576273bf81bfbbad39a76f4e`). Prior [failed qualification 48865241853](https://github.com/fennokw/PODA/actions/runs/48865241853) retained for traceability; its other seven groups passed. The corrected run was executed and inspected, not presumed successful.
- [Linux architecture/integration 48870161883](https://github.com/fennokw/PODA/actions/runs/48870161883): both jobs **success** on the certified SHA. **533 passed, 2 skipped, 0 failed** in the main integration invocation; separate **8 passed** memory-pairing tests. Source audit vetted 365 files, compilation and static execution inventory passed (zero violations); 100,000-node indexed recall returned 24/24 correct top-1 (median 51.274 ms, p95 53.401 ms). This static inventory is not a universal security proof.
- [Apple Silicon desktop 48865241858](https://github.com/fennokw/PODA/actions/runs/48865241858): both jobs **success** on `2bc6ddd8093dc7a93b66f66c097152ad29e470ae`, the production-identical preceding revision. Swift native compilation, packaged-backend smoke (**5 passed**), full Python suite (**645 passed, 19 skipped, 8 subtests passed**), separate memory pairing (**8 passed**), managed Hindsight (**1 passed, 6 deselected**), and artifact upload (16566027153) succeeded. GitHub compare confirms the sole difference between that revision and the certified SHA is the qualification corpus in `tools/brain_context_native_acceptance.py` (28 additions, one deletion). [Latest desktop run 48870161889](https://github.com/fennokw/PODA/actions/runs/48870161889) source preflight passed; its full Apple Silicon job was queued when this evidence was assembled. This is not a claim that the latest packaging job completed. Final-revision packaging remains Milestone 20.

### Scope and next step

Milestone 11's actual-model reference and unfamiliar-application fixture gates, and the integration regression gates, are satisfied. The benchmark is a finite synthetic test, not a guarantee of 100% accuracy on real personal history; the two unfamiliar fixtures are not physical Mac or live VirtualDJ/Electron tests. The original specification's Step 11 acceptance requirements were recovered from prior project context and the repository tracker; the full standalone source file was not directly available. No live personal accounts or applications were accessed, no authorization/replay gates were waived, and no subsequent milestone is certified here. Overall release remains HOLD.

Proceed with **Milestone 12: Unified experience and memory**.

## Milestone 12 — prior qualification (2026-12-11; superseded by reopened audit)

Starting revision: `713ae32b384c287d685ae53f251c29f33001ea4f` (Milestone 11 certification).

Certified **code baseline**: `c85606c48836e179f7a4dd521597b1e78d3aaa13`. This tracker-only certification commit does not alter the tested implementation. The original 706-line Single Brain specification was recovered and used for this milestone.

### Implementation and repaired defects

- Canonical retained chronology uses exact stream sequences and predecessor/successor identities, independently of semantic topology. Paginated seek traversal preserves live/archived text, deletion slots, timestamp offsets, recorded provenance, and explicit reply/branch source relationships; the latter are derived only from recorded metadata, not guessed from proximity. Assistant response metadata now explicitly records its request identity.
- Preserve prior source content versions and retrieve the historical revision valid at the selected cutoff. Redacted and forgotten sources remove their prior content and revision search entries. Temporal queries use UTC-normalized date intervals, explicit month/year as-of boundaries and exact sequence boundaries for unique relative-event anchors, including equal timestamps. Ambiguous anchors and invalid dates cannot fall back to unrelated current memory.
- Canonical and revision FTS updates use stable integer search identities rather than mutable SQLite rowids. Rebuildable indexes are migrated transactionally, preserve search after VACUUM, and use indexed pagination. Added migration backup coverage for new schema markers.
- Historical context suppresses unrelated observations, checkpoints, imported references, semantic fallback and unscoped recent turns; character-budget checks preserve whole evidence entries. The actual inference runtime retains its existing tokenizer-based context fitting. Fixed prompt assembly's shadowed context-engine import.
- Region membership and parent-child edges participate in bounded associative traversal. Real embedding-derived overlapping regions repair an invalidated anchor using a surviving source-valid member while preserving a locked label and identity. Pending regions do not influence recall; position-only graph edits no longer invalidate embeddings or memberships. Committed graph strength changes alter activation, and rollback restores it.
- Added a 100,000-event chronology gate, expanded unit tests and a real local embedding qualification through the production memory transaction and recall APIs. No existing acceptance assertion was relaxed. Added Step 11 workflow triggers for the underlying memory/context modules.

### Reproducible evidence (all exact code revision above)

- [Architecture and integration 48878104842](https://github.com/fennokw/PODA/actions/runs/48878104842): both jobs succeeded. 167 Brain unit tests run (2 skipped), 10 native routing, 4 semantic selection, 5 verification provider tests and static inventory pass; **550 integration tests passed, 2 skipped, 2 warnings**; separate **8 memory-pairing tests passed**. Counts overlap; do not add as a unique-test total. Execution audit reports no violations in its static scope.
- Canonical chronology benchmark: **100,000/100,000** exact retained text, IDs, sequence and adjacent link identities, including 1,000 archived/compacted messages. Four synthetic streams, in-memory SQLite; 5.756 s ingestion, 0.067 s archival, 0.725 s full pagination, 43,188,224 bytes of SQLite pages; earliest retained event recalled and prompt budget enforced.
- Synthetic 100,000-vector retrieval benchmark: indexed top-1 24/24, candidate coverage 24/24, 64-dimensional synthetic embeddings, median 61.222 ms / p95 64.711 ms vs baseline median 117.767 ms / p95 123.472 ms. Not a benchmark of 100,000 real Nomic embeddings.
- [Actual unified memory qualification 48878104868](https://github.com/fennokw/PODA/actions/runs/48878104868), artifact 16571236885: real local llama.cpp CPU inference with pinned `nomic-embed-text-v1.5-f16` (768 dimensions), isolated encrypted synthetic profile. Two overlapping region memberships across conversations, scope isolation, locked region repair, forgotten event exclusion, exact preserved embedding/chronology/membership snapshots. Production graph movement increased geometry affinity 0.490 → 0.716 and overall recall score 1.3340 → 1.4059; text cosine remained 0.868. Uncommitted draft unchanged, reversal restored geometry affinity 0.490. No model stubs.
- [Actual Step 11 regression 48878104853](https://github.com/fennokw/PODA/actions/runs/48878104853), artifact 16571890510: 8/8 groups pass, 20/20 exact held-out reference identities and zero wrong targets, both unfamiliar application fixtures pass. Synthetic OS transport; real local model.
- [Desktop macOS 48878104855](https://github.com/fennokw/PODA/actions/runs/48878104855), artifact 16570108928: source preflight, native Swift compile/smoke, build/sign/launch, packaged backend **5 passed**, full Python suite **662 passed, 19 skipped, 8 subtests passed**, separate memory-pairing **8 passed**, JavaScript regressions and managed Hindsight **1 passed (6 deselected)**. Both jobs succeeded.

### Completion and scope

Every Step 12 tracker criterion passes. Chronology and relative-event retrieval operate over retained evidence; unavailable pre-migration messages are not invented, and redaction/deletion may intentionally remove text. Date cutoffs and source versions are bounded evidence, not a claim of exhaustive historical knowledge. Explicit source branch links are retained where supplied; full branch/history UI and end-to-end editor interactions remain in the later UI milestone. All qualification data are synthetic; actual personal-profile, live account and physical Mac acceptance remain separate. Full privacy/migration/recovery qualification, whole-system model benchmarks, procedural learning and release acceptance remain their own later milestones. No merge or adapter deployment performed.

**Post-push acceptance audit:** canonical chronological reconstruction, committed recall influence, temporal retrieval and historical revisions, region overlap and scoped traversal, bounded context, regression and desktop gates passed on the certified baseline. Step 13 is next; overall release remains HOLD.


## Milestone 12 — reopened audit (2026-12-12)

The previous certification did not test cross-stream branch relationships. The explicit relation migration incorrectly required the parent and child to be in the same stream. Reopened until actual cross-stream ingestion, migration, parent version context, deletion safety, timeline branch creation and regression gates pass. Prior measured evidence is retained but does not certify the corrected revision.


## Milestone 12 — recertified (2026-12-12)

Starting revision: `a76cd2c538e3fe88db2d9af46967d50b23be0ba2`.
Certified **code baseline**: `5c85fd7e1c87e27842a4c1fd46c62c66ca7c6651`. The following tracker-only certification does not change tested production or test code.

### Reopened defect and corrections

- `bf097e3c58629987646f152ac73adad953ccbca8`: explicit cross-stream branch relationships now retain a source event and its selected revision without comparing sequence numbers from separate streams. Added persistent branch origins, canonical first-user-event linkage, actual Brain timeline branch creation into a new Work Discussion, bounded historical branch evidence in context resolution, and branch-source navigation. No inherited tool permissions, approvals, execution state or objective state. Original chronology remains intact.
- `36fe4eccf137f37349f1a2791fbd62d4d2709d08`: rejects indirect ancestry cycles through chronological predecessors, preserves exact selected source version across same-timestamp edits, and opens the precise source timeline page.
- `5c85fd7e1c87e27842a4c1fd46c62c66ca7c6651`: v5 migration replaces obsolete lineage triggers, repairs malformed cyclic relations and reports rejected links. Adds real chat system-prompt and frontend DOM regression coverage for branch creation and exact source navigation. Forgotten source content is excluded. No existing security or acceptance assertion relaxed.

### Exact-revision evidence

- [Architecture and integration 49017375278](https://github.com/fennokw/PODA/actions/runs/49017375278): both jobs success. 171 Brain unit test executions (2 skipped), 10 native routing, 4 semantic selection and 5 verification-provider tests; **556 integration tests passed, 2 skipped, 2 warnings**; separate **8 memory-pairing tests passed**; static execution inventory zero violations. These counts overlap and are not additive unique-test totals.
- Canonical chronology gate: **100,000/100,000** exact retained events including 1,000 archived, 7.282 s ingest, 0.064 s archive, 0.718 s full pagination, 43,212,800 SQLite bytes. Synthetic 100,000-vector retrieval: 24/24 exact top-1, indexed median 60.373 ms / p95 63.535 ms versus bounded baseline median 116.795 ms / p95 123.874 ms.
- [Actual unified memory qualification 49017375257](https://github.com/fennokw/PODA/actions/runs/49017375257), artifact 16635024117: success with actual local 768-dimensional Nomic embeddings. Committed graph move increased geometry affinity 0.490 to 0.716 and recall score 1.3340 to 1.4059, with unchanged 0.868 text cosine; reversal restored original affinity. Overlapping regions, locked-region repair, scope and forgotten-source exclusion passed.
- [Actual Step 11 regression 49017375303](https://github.com/fennokw/PODA/actions/runs/49017375303), artifact 16635696137: success, 8/8 groups, 20/20 exact reference identities, zero wrong targets, both unfamiliar-application fixtures passed with real local model and synthetic OS transport.
- [Apple Silicon desktop 49017375266, attempt 2](https://github.com/fennokw/PODA/actions/runs/49017375266/attempts/2): both jobs success on the exact certified SHA. Native Swift compilation/smoke, build/sign/launch, packaged backend **5 passed**, full Python suite **668 passed, 19 skipped, 2 warnings, 8 subtests passed**, separate **8 memory-pairing tests passed**, **24 frontend regressions passed**, managed Hindsight **1 passed, 6 deselected**. Signed macOS artifact 16636460398 uploaded successfully.
- The first desktop attempt (job 150772203867) failed on a one-second HTTP read timeout during the initial filesystem-grant POST, before the force-quit operation in the relaunch fixture. An earlier corrected revision passed the full Mac suite (49016871723). The failed job was rerun on the identical source SHA without relaxing the test or modifying runtime code; all tests then passed. The underlying cause of that single timeout is not established, and the rerun is not proof that timeouts can never recur.

### Completion audit and scope

Step 12's retained chronology, source relations including cross-stream branches, temporal revision retrieval, committed recall influence, associative regions, bounded context, migration, actual chat and timeline integration, and regression qualification pass. Original missing lineage behavior is no longer deferred to a later UI milestone. Work Discussions are used for branch creation, preserving independent authorization. Test inputs and model qualification profiles are synthetic; no real personal profile, connected accounts or physical user Mac were accessed. Full UI, privacy/recovery and release acceptance remain separate later milestones. No merge or deployment performed.

**Post-push acceptance audit:** all four completed qualification workflows were inspected against the identical code baseline, including the successful desktop rerun and uploaded artifact. Certification records evidence only; Step 13 is next. Overall release remains HOLD.

## Milestone 13 — PASS (2026-12-13)

Starting revision: `fcd29105b4bcc11ddfac2f89e4669bb1ed2404dd`.
Certified baseline: `85305a124b88e08a5b53a9b4359d66d5fb0fbca8`. Production code is identical to `bce87eec0bd8864b22de651e203e3f81c10f9be3`; the sole intervening file change expands `tools/brain_sleep_acceptance.py` to exercise actual planner reuse. The original Single Brain specification's procedural-learning and consolidation requirements informed the audit.

### Implementation and acceptance

- Durable, bounded, transactional Sleep source and completed-workflow queues replace dependence on mutable SQLite rowids. Manual and opt-in scheduled idle Sleep share the pipeline. Jobs record running/enriching/completed/failed/interrupted states and deferred enrichment; restart preserves unconsumed evidence. Regions are refreshed through local embeddings, and reviewed procedures can yield training drafts without creating consent or deploying a model adapter.
- Only retained eligible user teachings/corrections and completed workflows with complete, typed and contract-bound proof sets can become candidates. Bare successful receipts and unverified assistant conjecture do not establish verified procedures. Preserve all exact readback criteria, ordered observed successful steps and their receipt identities; evidence is historical, never dispatch authority. Source, objective, criterion, dispatch or receipt changes invalidate affected workflow evidence and retire obsolete procedures.
- User review records version, source hash, scope, prerequisites, steps, expected effect, verification, failure modes and supersession. Stale revisions and conflicting reviewed same-scope methods require explicit reconciliation. The Brain UI exposes candidate drafts, evidence, revisions, supersession and job status. Corrections inhibit obsolete derived memories, including pre-edit cached text after reapproval. Forgetting removes review/search content. Existing explicit teaching approvals without structured fields retain a compatibility path; verified workflow approval requires explicit structured review.
- Canonical context and native/planner paths consume reviewed procedures as applicable evidence only. Date-scoped method retrieval preserves exact reviewed version and provenance while separating current approval from historical review. Ambiguous, retired, or unavailable historical methods cannot be activated; actionable prompts omit obsolete instruction bodies and historical echoes. Live connector date filters remain distinct. A real-model failure at `4183ba0c` (retired dated method returned its old marker) was fixed without relaxing the acceptance assertion.
- A recurrent macOS packaged relaunch fixture timed out on its initial grant POST. Grant plus scoped capability ledger now commit atomically on one encrypted connection; startup maintenance probes are staggered and older ledger snapshots cannot overwrite newer recorded state. The unchanged one-second timeout fixture passed on the corrected production revision. The original timeout's exact causal timing is not established; this result does not guarantee that all future timeouts are impossible.

### Verified evidence

- [Actual procedural learning and Sleep 49155586093](https://github.com/fennokw/PODA/actions/runs/49155586093), artifact 16693627583, exact certified baseline: success with pinned local `qwen3-vl-4b-instruct-q4_k_m` and `nomic-embed-text-v1.5-f16` under llama.cpp CPU inference. **8/8** exact recall/abstention cases passed, including before review, after review, dated approved method, explicit correction, dated retired method, forgetting, verified workflow recall and proof retirement. Real subprocess crash exit 19 preserved the encrypted queue and rolled back the partial transaction; restart marked the job interrupted, and subsequent Sleep processed the retained event and real embedding. A successful sandbox workflow qualified only after independently verified readback. The actual local planner reapplied its reviewed procedure to a fresh synthetic file and distinct objective, generated the exact new target and marker, did not write before fresh approval, preserved the original file, and completed the new goal only after typed readback verification. No model stubs, inherited approvals or personal data.
- [Architecture and Linux integration 49155586083](https://github.com/fennokw/PODA/actions/runs/49155586083), exact certified baseline: both jobs success; 183 Brain unit test executions, 10 native routing, 4 semantic selection and 5 verification provider tests; **573 integration tests passed, 2 skipped, 2 warnings**; separate **8 memory-pairing tests passed**; static execution inventory zero violations. Exact reconstruction **100,000/100,000** retained experiences including 1,000 archived. Counts overlap and must not be added as a unique-test total.
- [Actual unified memory regression 49155320539](https://github.com/fennokw/PODA/actions/runs/49155320539), artifact 16693546138, identical production code: success; real 768-dimensional embedding inference, two overlapping region memberships, locked-region repair, reversible recall influence (geometry 0.490 → 0.716 → 0.490), unchanged embeddings and chronology, forgotten-source exclusion.
- [Actual context/native regression 49155320604](https://github.com/fennokw/PODA/actions/runs/49155320604), artifact 16694001468, identical production code: success, **20/20** held-out reference identities, zero wrong targets and both unfamiliar application fixtures passed with actual local model and synthetic OS transport.
- [Apple Silicon desktop 49155320508](https://github.com/fennokw/PODA/actions/runs/49155320508), artifact 16693589776, identical production code: both jobs success. Native Swift compile/smoke, build/sign/launch and packaged backend **5 passed** including previously failing relaunch fixture; full macOS Python suite **685 passed, 19 skipped, 2 warnings, 8 subtests passed**; separate **8 memory-pairing tests passed**; frontend regressions including Sleep review/supersession passed; managed Hindsight **1 passed, 6 deselected**. The duplicate desktop workflow on the test-script-only revision is not needed to establish the identical production code's platform result.
- [CPU adapter regression 49155320568](https://github.com/fennokw/PODA/actions/runs/49155320568), identical production code: both F16 and Q4_K_M jobs passed. Other triggered neural-training/adapter matrix runs are not Step 13 acceptance gates and no outcome is claimed here.

### Post-push completion audit and scope

Reviewed durable procedure acquisition, typed proof provenance, explicit human approval, applicability/supersession, obsolete-source inhibition, dated recall, idle/manual consolidation, crash/restart, training draft consent, production planner reuse with fresh approval, Linux integration, actual-model regressions and Apple Silicon packaging/verification. All Step 13 acceptance gates pass on the certified source. No identified achievable Step 13 implementation gap remains. Actual-model and desktop qualification used isolated synthetic profiles and hosted runners; no personal profile or physical user Mac was accessed. This milestone does not certify later neural adaptation, whole-system benchmarks, privacy/recovery or release acceptance. No merge or adapter deployment. Overall release remains HOLD; Step 14 next.

## Qualification evidence after milestone 13

Release remains on hold. Results cover the named models, tasks and source revisions.

| Evidence | Observed result |
|---|---|
| Two-cycle learning on `d6f731f` | [F16](https://github.com/fennokw/PODA/actions/runs/49726794175/job/153183165802) and [calibrated Q4_K_M](https://github.com/fennokw/PODA/actions/runs/49726794175/job/153183165870) passed. On calibrated Q4 each lesson improved from 0/4 to 4/4 on independently reviewed targets, controls stayed at 4/4 and the second adapter retained 8/8 earlier answers. Source retirement and rollback passed. The original Q4_K_M failed a frozen comparison before training, answering 2 when the expected larger integer was 6. The calibrated GGUF has a distinct identity. |
| Transfer with F16, two cases per domain | Baseline and neural-only reasoning 2/2, coding 1/2, communication 2/2. The neural arm improved taught-fact transfer from 0/2 to 2/2. Retrieval-only and combined each scored 2/2 on the taught fact and 1/2 on reasoning. This sample cannot establish broad capability preservation. |
| Reversible neural experiments | On a local Qwen source model, activation intervention changed held-out logit vectors by L2 distances of 81.49 and 72.48. Removing the intervention restored both baselines exactly. A separate direct GGUF parameter edit changed the copy's fingerprint. Baseline and restored text and first-token top-five log probabilities matched. The observed output on the edited copy also matched. |
| Production chat comparison | Pre-Single-Brain revision `48f1047` and the initial candidate both scored 2/4 using the same calibrated Q4 and llama.cpp binary. Each produced zero action receipts. They missed the correction and returned a sentence for a label-only request. |
| Recovery, UI and packaging | `d36a05e` validated portable encrypted restore, safety backups, concurrent-write rejection, real Chromium draft discard, commit and readback. [macOS desktop on d6f731f](https://github.com/fennokw/PODA/actions/runs/49726794215) passed. Final-revision qualification remains open. |

## December 18 continuation — recovered import and ordinary-chat acceptance

The handoff patch was recovered against `56a43e30919739fdcd8e7195cfd3d289c1ec0249`.
Release qualification may use calibrated Q4_K_M (owner-approved); the original uncalibrated
Q4 failure above remains a required diagnostic, not a passing result.

- Normal chat: real local Qwen2.5 Q4 and CPU llama.cpp, same model and runtime bytes in both arms.
  Case-sensitive exact-match baseline 1/4; corrected candidate 4/4 (WILLOW, JUNIPER,
  PLUM, 5), with zero action receipts. The first three are grounded literal
  responses from canonical user-authored evidence after contextual classification,
  not claims of model memorization. The unrelated control goes through generation.
  Timings were affected by concurrent workloads; no general speedup is asserted.
- Independent imported ChatGPT/Claude fixtures: 4/4 exact answers (ELM, MAPLE, PINE, 6)
  through the same ordinary chat endpoint. Initial imported run failed before the
  Work Discussion exclusion was corrected. ZIP HTTP streaming: 64,000,000 bytes,
  1.06 s, canonical timeline and graph readback, zero receipts. The 10 GB real-export
  exercise is owner-deferred; byte-limit enforcement and cancellation are tested.
  Imports use stable source identities and canonical tombstones, with transactional
  cancellation and derived-profile lineage invalidation.
- Local Brain and import regression suite: 268 passed, 3 skipped. Actual Chromium
  verified native import, immediate timeline and graph search, seven live Brain
  views, draft discard, commit and reload against an encrypted synthetic profile.
- Direct checkpoint experiment: on a separately fingerprinted Qwen F32 copy,
  output_norm.weight[0] changed from 3 to 4. First-token Apple logprob changed
  from -0.14174558 to -0.13070068 and Ban from -2.25752926 to -2.34200072.
  Text remained Apple; rollback restored text and probability vector exactly;
  base bytes remained immutable. No claim of targeted semantic weight editing.
- Expanded transfer probe now uses four held-out cases per reasoning, coding and
  communication domain, requiring each retrieval/neural/combined mode to preserve
  baseline-correct controls. This is a stronger test, not a new passing result.

### Remaining release acceptance

Prior two-cycle F16 and calibrated-Q4 passes establish milestone 14 evidence on
the earlier tested revision. Expanded real-model transfer/composition and final
exact-revision platform qualification remain outstanding. The limited paired
chat test is not a whole-system action, objective, safety and resource benchmark.
The earlier successful desktop artifact is not a downloadable build of these
changes. Do not mark milestones 14–20 or the entire release certified until all
applicable final gates have passed. All new measurements use synthetic profiles;
the owner's real large-export and physical Mac checks remain separate.


### Follow-up browser and scalability checks

On the production-equivalent `d08f4dc` / `f5d1516` source, isolated Chromium also
paused and resumed an actual synthetic objective through the UI, discarded an
association weight draft, committed a new weight, inspected its recorded revision,
and rolled back to the original weight through the real API. The test checks
the rendered numeric values and HTTP success; it is not a substitute for an
actual-model neural inspector experiment. The expanded browser test exercised
multiple chronology streams by selecting the exact imported stream rather than
assuming it was first.

The fresh 100,000-event synthetic chronology gate reconstructed 100,000/100,000
events (1,000 archived), including recall of the earliest retained item. Indexed
synthetic-vector top-1 was 24/24 at 1k, 10k and 100k; at 100k median/p95 indexed
97.547/121.398 ms vs bounded baseline 183.873/329.906 ms. This benchmark used
64-dimensional synthetic embeddings and concurrent workloads, not a claim of
real-model or end-user latency.

Local JS regressions 25 passed; separate memory pairing 8 passed. An initial
unfiltered Python run yielded 716 passed, 21 skipped and 6 failures: five
packaged-backend tests require the absent macOS build, and scanned PDF OCR lacked
the declared RapidOCR dependency. The isolated OCR case passed after installing
the pinned package. The Mac packaging workflow is still a required release gate.

### Latest import failure handling and recorded evidence

A real constrained SQLite/SQLCipher import transaction (using max_page_count,
not a mocked failure or filling the machine's disk) now returns HTTP 507 and
leaves event/import counts unchanged, without a surviving staging table.
All 11 importer tests pass. The 10 GB real export remains owner-deferred.
The final paired ordinary-chat rerun scored 1/4 baseline vs 4/4 candidate with
zero receipts; see [paired report](qualification/2026-12-18-paired-chat.json),
[independent import report](qualification/2026-12-18-imported-chat.json), and
[direct weight experiment](qualification/2026-12-18-weight-probe.json).
The reports retain their original local commit/dirty-tree metadata.
On production revision d08f4dc, actual unified memory, native/context,
and procedural learning and Sleep workflows passed; integration passed on
f5d1516, which adds only qualification harness/workflow changes. These do not
certify subsequent changes or the pending full transfer/desktop gates.

### Expanded model transfer — actual failures and repair

The CPU qualification for d08f4dc completed both sequential cycles successfully
in F16 and calibrated Q4 (retention and retirement/rollback passed), but the
expanded independent transfer gate failed in both formats. Neural-only learned
4/4 vs 0/4 baseline, and preserved every baseline-correct independent control.
Retrieval and combined modes incorrectly answered COBALT on a shelf arithmetic
control; combined also answered COBALT on a literal-copy control. The original
uncalibrated Q4 again failed the frozen baseline before training. See jobs
[calibrated Q4](https://github.com/fennokw/PODA/actions/runs/50380324702/job/155430969177),
[F16](https://github.com/fennokw/PODA/actions/runs/50380324702/job/155430969827),
[original Q4](https://github.com/fennokw/PODA/actions/runs/50380324702/job/155430969955).

The root diagnostic showed the lesson entered the resolved evidence for unrelated
questions. Canonical lexical retrieval now excludes grammar and output-form
words; these words are not evidence of a shared subject. Added a regression
with the actual failed prompt shapes and retained lesson that rejects both
unrelated matches while preserving subject-specific recall. The real transfer
gate is unchanged and must be rerun, not inferred from the unit test.

### Paired artifact outcome and release checks

The added synthetic CSV task exposed genuine failures in both original main
and the initial candidate: they returned prose or no verified CSV. A Markdown
reply download is not a successful CSV task. The candidate now routes a
self-contained structured export directly through the existing cognitive
route and scoped artifact execution. Local inference emits a constrained
table representation; the backend checks rectangular string cells and
serializes them with delimiter escaping. Direct sandbox write passes the
existing dispatch/receipt checks. The real local model produced exact
`name,count\nalpha,3\n` bytes, one succeeded sandbox_write receipt, no
other receipts, and no external grant. Invalid prose with a comma is no
longer accepted as an unfenced header-only CSV. See original
[baseline failure](qualification/2026-12-18-baseline-artifact.json),
[intermediate failure](qualification/2026-12-18-artifact-intermediate-failure.json)
and [candidate artifact readback](qualification/2026-12-18-candidate-artifact.json).
The successful isolated artifact run is not a full paired objective benchmark.
The combined paired workflow now includes the artifact task.

On e72c06e, [integration](https://github.com/fennokw/PODA/actions/runs/50381499358),
[production chat and browser](https://github.com/fennokw/PODA/actions/runs/50381499411),
and [Apple Silicon desktop](https://github.com/fennokw/PODA/actions/runs/50381499413)
all succeeded; macOS artifact 17265786021 was published. This precedes the
retrieval and artifact-generation corrections and is not their release build.
The updated Brain/import local suite passed 270 tests (3 skipped); the new
structured-export regression tests passed. The exact final reruns remain
mandatory.

A subsequent local retrieval-only diagnostic on the same pinned public Q4
checkpoint found one remaining lexical match: the pronoun "its" linked a
Python literal question to the unrelated lesson. Pronouns are now excluded
from lexical subject evidence, together with the existing formatting terms.
Across the frozen 16 transfer prompts, the canonical lexical candidate
check retrieves the relevant lesson on all four target prompts and none
of the twelve independent controls. The focused regression run passed
24 tests. This is candidate-selection evidence, not a completed numerical
transfer or model preservation run.

### Subsequent qualification: retrieval, structured outcome, neural UI and privacy

Source-equivalent local revision 7f3ed76 is GitHub revision
[22c65bdd](https://github.com/fennokw/PODA/commit/22c65bdd08fca9506a1f5eef4b3bb9c1d6764b3f).
The stock Q4 retrieval-only diagnostic initially failed the Python literal
control (None became NaN). After excluding pronoun-only matching, the real
same-checkpoint run scored learned 0/4 -> 4/4, reasoning 2/4 -> 2/4,
coding 3/4 -> 3/4, communication 4/4 -> 4/4. Every baseline-correct control
was preserved and all twelve independent controls had empty evidence.
See [failure](qualification/2026-12-18-transfer-retrieval-check.json) and
[repair](qualification/2026-12-18-transfer-retrieval-check-fixed.json).
This does not replace the approved calibrated Q4 and F16 trained
four-condition comparison.

The [paired production chat and artifact report](qualification/2026-12-18-paired-chat-and-artifact.json)
records the exact clean local tree, same GGUF and CPU runtime in both arms,
original main 1/4 vs candidate 4/4 recall accuracy; baseline CSV failed,
candidate exact verified CSV bytes with one scoped write receipt. Recall
latencies (seconds), respectively: 40.605/9.207, 40.729/5.758, 30.596/5.378,
37.426/20.230; artifact 112.49/4.157. The first three answers use grounded
literal values instead of model generation; elapsed times include concurrent
workloads and are not universal latency predictions. Database bytes
557056/1581056; process peak RSS bytes 104218624/114143232, child peak
2235338752/2094624768. The independent imported fixture again answered 4/4
with no actions ([report](qualification/2026-12-18-imported-chat-rerun.json)).
GitHub [paired chat/import/browser](https://github.com/fennokw/PODA/actions/runs/50422751396),
[integration](https://github.com/fennokw/PODA/actions/runs/50422751217) and
[unified memory](https://github.com/fennokw/PODA/actions/runs/50422751278)
passed the 22c65bdd revision.

Actual Chromium neural inspector, checkpoint creation, compare, rollback and
discard passed using the pinned public Q4 file's F32 output_norm.weight tensor.
The UI inspected the 339-tensor checkpoint, created a separate copy changing
the first norm weight from 3 to 4, and measured a changed Apple first-token
log probability (-0.0038593281 -> -0.0037150164), with text unchanged.
Rollback restored the exact baseline probability vector; discard removed the
copy and left original bytes intact. The [browser report](qualification/2026-12-18-neural-browser.json)
and tools/brain_neural_browser_acceptance.py provide evidence and reproduction.
These operations do not establish precise semantic localization.

A disposable encrypted imported profile canary audit found old token bytes in
the FTS5 index segments after forget/reimport, despite no searchable result or
plaintext file. See [failure](qualification/2026-12-18-import-residue-failure.json).
Explicit source forget, memory edit deletion/commit and retention now compact
all four affected FTS indexes within their transaction. Existing profiles get
a one-time compatible FTS optimize migration and an encrypted pre-migration
backup; imports batch index compaction for retired profiles. The
[repaired audit](qualification/2026-12-18-import-residue-repaired.json)
found no canary in any readable logical table or plaintext profile file,
kept the tombstone, and added only the new source message on reimport.
This is not physical secure erasure, and old backups and external exports
remain separately subject to owner retention. The reproducer is
tools/brain_import_privacy_acceptance.py. The old Q4 failure remains recorded.

### Explicit time-scoped factual recall

A paired production chat follow-up seeded the same three dated native
messages in each revision. The original main answered the June and unrelated
June questions with correct values but extra prose; it returned stale JADE
instead of INDIGO for July (0/3 exact). The initial Single Brain candidate
answered 2/3 exact, also incorrectly returning JADE for July despite the
correction being present in its time-bounded evidence. See
[paired failure](qualification/2026-12-18-dated-pair-failure.json).
The focused factual path now uses only the historical revision of canonical
evidence within an explicit as-of period, orders by occurred-at time rather
than import arrival sequence, and requires a subject term outside the
literal assignment field. It declines cross-stream or field-only ambiguity,
relative-event or prior-value questions, and nonliteral requests. No
classifier or current-chat evidence is introduced into this path.

The repaired real candidate returned JADE, INDIGO and AMBER exactly (3/3,
zero action receipts), with elapsed times 9.16, 5.26 and 5.34 seconds on the
local pinned Q4 runtime. See [raw candidate report](qualification/2026-12-18-dated-candidate-fixed.json)
(the local tree was dirty during this precommit test). The paired
qualification tool and CI now support the independent dated fixture using
the original baseline and exact revised checkout. No neural acceptance
threshold was changed.


## December 19 — final repository-side release qualification

The tested production source is GitHub commit
`4d28fca2f6e7c6f887cd6c63efc0262d07467c64` (tree
`2d1d00b43c188e6d447b733a51eb4383567b5a63`). The owner's current request
authorizes publishing to main after qualification. This certification
commit changes documentation only; it does not alter the qualified code,
dependencies, test harnesses or package. Earlier HOLD notices and failures
above are retained as dated historical records.

| Exact-source qualification | Result |
|---|---|
| [CPU adapter sequential retention and independent transfer](https://github.com/fennokw/PODA/actions/runs/50424777577) | PASS, F16 and calibrated Q4; original stock Q4 diagnostic FAIL |
| [Integration and architecture](https://github.com/fennokw/PODA/actions/runs/50424777602) | PASS, 611 passed / 3 skipped + 8 isolated memory pair tests; encrypted import deletion audit, chronology and scalability gates |
| [Actual native/context](https://github.com/fennokw/PODA/actions/runs/50424777642) | PASS, 20/20 exact reference targets, zero wrong targets, unfamiliar synthetic UI fixtures |
| [Actual unified memory](https://github.com/fennokw/PODA/actions/runs/50424777645) | PASS |
| [Actual procedural learning and Sleep](https://github.com/fennokw/PODA/actions/runs/50424777592) | PASS |
| [Paired production chat, imports and browser](https://github.com/fennokw/PODA/actions/runs/50424777616) | PASS, ordinary 4/4, dated 3/3, imported 4/4, exact CSV readback, actual neural browser experiment |
| [Apple Silicon macOS desktop](https://github.com/fennokw/PODA/actions/runs/50424777622) | PASS, signed app package and launch, 5 packaged-backend tests, 718 passed / 20 skipped plus 8 subtests, 8 memory pairing tests and managed Hindsight test |

The exact downloadable [PODA-macOS-arm64 artifact](https://github.com/fennokw/PODA/actions/runs/50424777622/artifacts/17283367642)
is 154,798,345 bytes. Archive SHA-256 from CI:
`60c268bad196fc7850c70556f65d2cfb8827a7c517d2d76c70f4e2c6413843ea`.
The installer/source is also in the repository. Signing verification is
not an assertion of Apple Developer ID notarization.

### Milestones 14–15: actual model evidence

Both [F16](https://github.com/fennokw/PODA/actions/runs/50424777577/job/155583531060)
and [calibrated Q4](https://github.com/fennokw/PODA/actions/runs/50424777577/job/155583531491)
passed both sequential cycles, runtime quality, retention and source
retirement. Independent frozen transfer results (learned / reasoning /
coding / communication, four prompts each):

| Mode | F16 | Calibrated Q4 |
|---|---|---|
| Baseline | 0 / 2 / 3 / 4 | 0 / 1 / 3 / 4 |
| Retrieval only | 4 / 2 / 3 / 4 | 4 / 1 / 3 / 4 |
| Neural only | 4 / 2 / 3 / 4 | 4 / 2 / 3 / 4 |
| Combined | 4 / 2 / 3 / 4 | 4 / 2 / 3 / 4 |

All modes preserved every baseline-correct independent control. Every learned
target retrieved its source; none of the twelve unrelated controls did.
The [original stock Q4](https://github.com/fennokw/PODA/actions/runs/50424777577/job/155583532593)
failed the unchanged frozen baseline control floor before training and is
not qualified. The calibrated format is explicitly owner-approved. No
adapter was deployed into a user's model or profile.

### Milestones 16–20: acceptance boundary

The evidence and reproductions in the preceding entries cover the actual
neural feature/weight experiments, exact rollback, Browser graph revisions,
objective pause/resume, neural inspection, imported-source canonical recall,
encrypted source deletion and FTS compaction, migration interruption/recovery
and paired actual inference. The extra current/historical/independent
conversation and scoped write cases passed on the exact tested source.
The original broad benchmark is represented by a bounded paired production
chat/artifact workload plus independent native, procedural, scalability and
privacy gates, not a paired benchmark of every connector/application, an
external LongMemEval/LoCoMo result, or a universal latency claim.

Physical computer interaction on the owner's Mac, access to live connected
accounts, and the owner's real 10 GB export are not certified by synthetic
or CI fixtures. Reimport and deletion were independently exercised on
synthetic fixtures, including encrypted logical residue; physical secure
erasure of storage and already-existing backups is not guaranteed. Full
semantic localization of arbitrary model weights is not claimed.
These are explicit validation/scope limits, not hidden test failures.
