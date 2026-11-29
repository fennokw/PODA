# PODA: OpenJarvis-inspired local runtime refinements

These changes adapt architectural ideas to PODA's existing encrypted SQLite, scoped grants, action receipts and llama.cpp runtime. No OpenJarvis runtime or cloud inference dependency is added.

## Upstream references

- [OpenJarvis operative agent](https://github.com/open-jarvis/openjarvis/blob/main/src/openjarvis/agents/operative.py): scheduled persistent agent state.
- [Learning and traces](https://github.com/open-jarvis/openjarvis/blob/main/docs/architecture/learning.md): evidence-driven routing.
- [Channel contract](https://github.com/open-jarvis/openjarvis/blob/main/src/openjarvis/channels/_stubs.py): transport-independent adapters.
- [Skill benchmark runner](https://github.com/open-jarvis/openjarvis/blob/main/src/openjarvis/evals/skill_benchmark.py): paired experimental conditions.

The implementation is PODA-specific; it does not vendor upstream code.

## Usage and design

### Adaptive model routing

System → Adaptive model routing shows up to 30 recent operational traces, from a bounded 500-record encrypted history. Chat feedback is also available beneath replies. The policy compares current installed fast and balanced profiles for ordinary Auto/Balanced chat only. Each candidate needs at least five rated observations, at least 90% observed helpful completion, and the selected candidate must be more than 15% faster by median elapsed time. Explicit modes and recognized higher-risk classes retain existing routing. Until enough feedback accumulates, the baseline router remains unchanged. The user can disable the adaptive decision and clear trace history. No prompts, answers, tool arguments, private connector contents or reasoning are recorded in traces.

### Durable daily automation

The same saved schedule revision owns a run, whether it starts on time or is recovered. Startup resumes the newest eligible interrupted run per schedule at most once automatically within the 24-hour window. Manual Resume safely reuses the same run. It rechecks the schedule revision and existing permissions; it does not create a second slot. Exact completed mutation receipts can be reused; interrupted or new mutations after prior write attempts are blocked because their effects cannot be safely inferred. Read-only evidence is fetched again under current permissions. Completed generated responses are persisted before message delivery. Uncertain message delivery is not retried. Checkpoints are removed after completion. Recovery is not a guarantee that every side effect is exactly once; uncertain writes need inspection. PODA must be awake/running.

### Unified message transport

AppleChannel and GroupMeChannel implement a common status, conversations, read, and send interface. Existing provider APIs, connection setup, account permissions, remote message polling and offline-mode gates remain in place. Normal sends return a shared delivery structure. Apple submission is not recipient delivery verification; GroupMe acceptance includes a message ID. No additional messaging provider is enabled.

### Local skill benchmarks

Add-ons → Saved skill instructions → Evaluate compares the same local model with and without the selected skill on three category-specific exact-answer fixtures and one isolated mock tool-call/receipt workflow. The simulated tool registry cannot execute real tools or access user data. The persisted report includes pass counts, timings, model identity, fixture version and a verdict. Skills remain disabled by default on import; evaluations never alter enabled state or grants. Results are a small synthetic benchmark, not a general quality or real-world workflow guarantee. No automatic finetuning is included.

## Verification

The integration suite is tests/test_openjarvis_integration.py. The macOS CI workflow includes new and existing daily automation, scheduling, messaging, learning, and skill tests. Frontend JavaScript is syntax checked during development; actual Mac model behavior, latency and provider delivery still require runtime testing.
