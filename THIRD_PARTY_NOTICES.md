# Third-party design references — PODA Native

This milestone contains original PODA Swift and Python code. It does not link,
vendor or run Cua Driver or OpenComputer; no upstream telemetry, hosted
inference, private macOS APIs or optional perception extensions are shipped.

The following MIT-licensed upstream source was reviewed for architectural
patterns. These references are pinned to the reviewed tree commits.

- Cua Driver, Cua AI, Inc. (2026), [repository](https://github.com/trycua/cua),
  [reviewed commit](https://github.com/trycua/cua/tree/0b7a14ae514900f65eae7da871795c2e09a86823):
  private worker transport over inherited pipes, fresh exact-target validation,
  bounded accessibility observations.
  [private worker](https://github.com/trycua/cua/blob/0b7a14ae514900f65eae7da871795c2e09a86823/libs/cua-driver/rust/crates/cua-driver/src/private_worker.rs);
  [exact target](https://github.com/trycua/cua/blob/0b7a14ae514900f65eae7da871795c2e09a86823/libs/cua-driver/rust/crates/platform-macos/src/ax/exact_target.rs).
- OpenComputer, 00cyre, [repository](https://github.com/00cyre/opencomputer),
  [reviewed commit](https://github.com/00cyre/opencomputer/tree/1008f179b54fd6d7ba13937d91f401624ebf9079):
  target change refusal, public accessibility APIs, user-interaction guard,
  background focus preservation.
  [TargetGuard](https://github.com/00cyre/opencomputer/blob/1008f179b54fd6d7ba13937d91f401624ebf9079/native/TargetGuard.swift);
  [InteractionGuard](https://github.com/00cyre/opencomputer/blob/1008f179b54fd6d7ba13937d91f401624ebf9079/native/InteractionGuard.swift).

If future revisions incorporate upstream source rather than architectural
ideas, retain the exact upstream copyright headers and MIT license text
alongside the corresponding code. Do not incorporate the optional Cua
perception extension without separate licensing review.

PODA uses Apple's public ApplicationServices, AppKit, CoreGraphics,
ScreenCaptureKit, Vision and CryptoKit frameworks. Optional local SearXNG
is an independently installed service, not a bundled component. Its upstream
search engines see the permitted query. Keyless Wikipedia and GitHub
discovery use public HTTPS endpoints and are subject to availability and
provider limits.
