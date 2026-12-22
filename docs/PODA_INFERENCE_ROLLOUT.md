# Inference performance rollout

This series builds on PR #51. Merge that prerequisite first, then merge the
nine numbered branches in order, using merge commits (not squash or rebase).
Retarget each next PR to main after merging its predecessor; do not merge a
later stacked branch into its predecessor if the intent is to land it on main.
PR #50 is independent and has not been included in this series.

1. Stable policy prefix and late-bound objective checkpoint.
2. A capable Balanced model is the default primary for unassigned general roles.
   Explicit role assignments, coding and vision choices remain respected.
3. Versioned request-local structured handoff, with receipt and evidence IDs.
4. Evidence byte-token ceiling, exact included-entry hashes, and bounded native
   token-count caching. The complete prompt still uses llama.cpp's tokenizer.
   Native reported slot capacity is used when available, and completion frames
   include acquisition, fit, and total inference times.
5. Single constrained classifier and exact request-local embedding reuse; pending
   vector updates run during idle maintenance, and uncached memory remains lexical.
6. At most one parked specialist, conditioned on measured memory; no assumed VRAM.
7. Optional automatic speculation based on synthetic paired qualification.
8. In-process compatibility metadata and privacy epoch; no persisted native KV.
9. Continual replay split isolation and source-review integrity on adapter load.

The local environment had no pytest, requests or SQLCipher. Source compilation
and JavaScript syntax checks passed. The available unittest suites passed 62
tests (3 skipped), plus 9 runtime/cache/adapter tests and 10 dependency-light
new checks. Full source, desktop, encryption, native model and device-specific
performance qualification must be run in the normal PODA environment.

For the target device, stop the desktop before running the native benchmark:

    python -m tools.speculation_benchmark --model qwen3-8b-q4_k_m --context 16384 --record

Choose Automatic in System → model manager → Speculative decoding to use the
recorded recommendation for the matching context size. The three synthetic trials are a narrow smoke gate,
not a general model quality or throughput claim; repeat with representative
long-context, tool-call and coding workloads. Compare cold and warm latency,
native cached tokens, memory pressure, accuracy, switch counts and actual
context capacity. Keep manual choice if it performs better.

Compatibility metadata rejects cross-session prefix reuse and stale model file
identity. This does not claim secure zeroization of native memory or lossless
resume after a process crash. The existing durable chat checkpoint continues
to represent logical task state. Cross-model KV export is intentionally absent.

Continual adaptation still requires explicit consent, a compatible base,
held-out independent evidence and verified quality gates. No personal data
is used for weight training automatically.
