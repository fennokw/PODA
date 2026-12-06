# PODA Native preview

This is a first release milestone, not a general desktop agent. It preserves
the existing local inference and Second Brain.

## Try it

1. Install the packaged Apple Silicon build. Open the target application and
   a unique titled window. Grant PODA Accessibility in macOS Privacy &
   Security. For window previews also grant Screen Recording.
2. Open Computer Use and select the app/window. Observe mode reads controls
   without editing. Supervised Edit currently supports Calculator and
   TextEdit only. Work on a local copy; TextEdit and other applications can
   independently synchronize documents.
3. Enter a local task, choose Suggest next action, and review the exact
   proposed operation. The action uses the current window and accessibility
   snapshot; if the target state changes it refuses. Each write requires
   individual approval. Text replacement uses AXValue and verifies the
   readback. A button press is reported as submitted, not task completion.
4. Capture local window preview uses ScreenCaptureKit and Apple Vision OCR.
   Neither image nor OCR is sent to an external service. Previews may contain
   visible sensitive material; do not capture windows you do not want PODA
   to inspect. They are not persisted by the Computer Use session.
5. Pause, stop, or use Command+Shift+Escape in the desktop app. A stop kills
   active native helpers; it cannot undo an already submitted action.
   Sessions expire after 15 minutes or disappear on backend restart.
6. In an ordinary Chat, use @desktop after selecting a Computer Use session.
   The planner can inspect the authorized native window or propose a single
   native action through existing approval/receipt infrastructure.

## Internet and research

The global header switch controls the existing offline setting. Turning it
on also enables automatic public research. This does not turn on newly
unapproved account permissions. Turning it off prevents new requests through
the managed connectors and public reader; public reads check the flag
during redirects and body retrieval. It is not a system-wide firewall.

Files & access > Web research provides three search providers:
- Free public sources (default): unauthenticated public GitHub repository
  search for coding-related queries, otherwise Wikipedia. Narrower than
  general web search. No paid key.
- Local SearXNG: independently install a SearXNG instance on loopback,
  enable JSON search output, and specify its local port. See the upstream
  [search API docs](https://docs.searxng.org/dev/search_api.html).
  Upstream search engines still receive public query terms. Rate limits
  and provider availability apply.
- Optional existing Brave key: the user may retain a previously configured
  provider; no paid provider is required.

A per-request public research scope admits only vocabulary present in the
current request plus a small generic vocabulary, and URLs explicitly
supplied or returned by public search. The gateway rejects obvious
credentials, emails, signed URLs, local paths, and suspicious long strings.
No classifier can prove that every user-supplied term is public. The gate is
conservative and can block valid queries; it does not prove anonymity or
protect against arbitrary same-user processes. Websites see the requested
resource or permitted query and source IP.

## Security and compatibility boundaries

The packaged native helper is a source-built Swift program with JSON over
inherited standard streams. It is launched under a deny-network sandbox
profile using the macOS sandbox-exec executable; absence of that executable
makes the preview unavailable rather than silently removing the sandbox.
That command is deprecated and its compatibility and Accessibility
responsible-process identity must be validated on supported macOS versions.
No Cua/OpenComputer runtime, telemetry, cloud provider, or external model is
bundled. Source-level attribution is in THIRD_PARTY_NOTICES.md.

PODA's existing local HTTP authentication protects cross-origin requests
but is not a boundary against all same-user processes. The driver sandbox
does not restrict network behavior of the target applications. Existing
legacy desktop bridge, shell/add-on tools and external browser navigation
are not brought under a complete OS-wide egress sandbox by this milestone.
Existing authorized account integrations are retained.

## Not in this preview

Full graphical mouse/keyboard dragging, independent cursor overlay,
general background autonomous action loops, Playwright managed browser
sessions, cross-platform Windows driver, demonstration recording/replay,
and persistent computer-use checkpoints. These require separate
implementation and real-device tests. No claim of universal application
control, no-leak guarantee, or measured latency until the relevant tests
pass.
