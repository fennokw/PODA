# PODA Native — Chat computer use

This native driver is PODA-owned Swift code, using local Apple APIs and the
existing local llama.cpp backend. It is launched in the network-denying
macOS sandbox. The existing Second Brain and internet switch are unchanged.

## Use from Chat or a Work Discussion

1. Open Chat and optionally turn on Work mode. Ask, for example,
   "Open VirtualDJ and play a song from my local library."
2. PODA lists installed/running application identities and WindowServer /
   Accessibility window metadata. A visible access notice identifies the
   exact target. If several windows match, choose the window in the chat.
3. Approve opening the application if needed, then approve its window scope.
   The scope is bound to this discussion, lasts 15 minutes, and is replaced
   only by a separately authorized window. No window contents are read before
   authorization.
4. Review each proposed local action, or explicitly choose Auto-OK for routine actions in the current authorized chat and window. Delegation expires after 15 minutes of inactivity, or when stopped, paused, or replaced. File movement, deletion, uncertain drags and sensitive operations are not automatically approved. The right-hand activity inspector shows each action and receipt. Semantic controls use Accessibility;
   custom-rendered windows use an assigned local vision model, ScreenCaptureKit
   and local Apple Vision OCR. Graphical approvals display the actual captured
   window and marked click or drag locations. Click, double-click, drag and
   bounded scroll are supported. Text replacement uses writable Accessibility
   fields; arbitrary graphical text entry is not implemented.
5. After each approved action PODA automatically observes and continues the
   original task in the chat. The agent does not treat a dispatched input as
   proof of the final task's success. It stops when the observed state supports
   completion, it encounters a blocker, or the step budget is reached.

The optional Computer Use dashboard remains available for manual monitoring,
window selection and supervised actions. It is not required for chat access.
Command+Shift+Escape, the stop button, and "Stop Computer Use" invalidate
pending access tickets and visual approvals. Already-submitted operations
cannot be undone by stopping.

## Window discovery and permissions

The driver uses public CoreGraphics WindowServer IDs for visible windows,
including custom-rendered and untitled windows; AX window matching uses
geometry, with an AX-only fallback. Exact bundle, PID, window, geometry and
control state are checked again before action. Graphical input temporarily
activates the target and checks for occlusion, recent user input, and changed
pixels in the target region. In delegated mode PODA posts events directly to the authorized process without explicitly activating it, checks the exact window and its pixels, and does not require the global mouse to be idle when another app is focused. Application support for background events is not guaranteed. If a target ignores them, PODA stops rather than silently taking over the foreground.

The actual Swift worker reports Accessibility, Screen Recording and input-event permission separately. An approved connection requests missing permissions through macOS. If the PODA row is already enabled but the worker reports denial, remove and re-add the current PODA.app or authorize the helper identity named by macOS. Quit and reopen PODA if required, then approve a fresh window connection. Graphical observation does not require Accessibility, while semantic edits and graphical input retain their respective OS permission checks. A local vision GGUF must be assigned or installed for graphical
control. macOS may require restarting PODA after granting permissions.

## Privacy boundary and limitations

Native chat operations are routed separately from internet research, mail,
memory recall and general tool planning. Screenshots, OCR and pixel fingerprints
remain local; previews are held in short-lived in-memory session state, not
saved to chat history. The helper has no third-party driver or telemetry API.
The target application itself may independently use the internet or sync files;
the native worker sandbox is not an OS-wide firewall. Review exact changes and
use local media/files. Sensitive or external-transfer operations are excluded
from generic native actions.

A source-built fixture tests discovery of an actual untitled WindowServer
window; synthetic chat tests exercise authorization, vision proposals,
continuation and cancellation. Actual input delivery in a particular installed
application and real-device TCC permissions still require testing on that Mac.
Windows and unrestricted autonomous background operation are not part of this
macOS integration.

## Repair after reinstall

Interactive installs use `~/Applications/PODA.app`. The native worker is now a separately identified app bundle (`com.fennokw.poda.native`) inside PODA's resources. The installer accepts `--reset-computer-use` to clear only Accessibility, PostEvent and ScreenCapture for the two PODA bundle IDs. The Computer Use panel has equivalent Repair permissions and Request permissions controls. Fully quit PODA after resetting; reopen, request permissions and approve the actual identity shown by macOS. Refresh verifies the worker rather than trusting a Settings toggle. If an old unbundled helper remains listed, remove that obsolete entry manually. The app cannot silently grant its own permissions.

Source installs default to ad-hoc signing. To preserve signing identity across updates, set `PODA_CODESIGN_IDENTITY` to a valid installed code-signing identity you control and use the same identity for subsequent builds. Ad-hoc builds can still require fresh grants. No other app's TCC records or PODA data are reset.

The dashboard lists installed and running applications, including apps in vendor subfolders under the standard Applications directories. Opening a closed app requires a separate approval; then select and authorize its exact window. Chat similarly proposes a launch before window inspection. Apps outside the scanned locations may not be listed.

### Evidence-driven task recovery

The planner now compares local before/after tile fingerprints and OCR, distinguishes a dispatched action from an observed interface change, and uses OCR rectangles to ground text targets. It can revisit a control after the UI changes, but will not blindly repeat no-effect input. Recovery tries a different visible strategy, then a final attempt informed by public documentation when the internet switch permits and a known public app name is available. Only fixed public application terms leave the device. Screenshots, local OCR, task text, and window titles never become search queries. If background input appears ineffective, a separately approved foreground-input checkpoint can temporarily activate the target. No such switch is automatic. The workflow reports unverified end conditions instead of claiming completion from input dispatch. Pixel changes and model observations are not independent proof of audio playback or application-specific state.

### Access and local launcher approval

The Access settings combine file grants and privacy controls. Broad local access widens filesystem scope to files the current OS user can access, but does not bypass OS permissions, connected-service scopes or the isolated code-testing runtime. Routine non-overwriting file creation and eligible backed-up, hash-validated text edits can run automatically. File moves, recoverable Trash, overwrites and execution remain separately approved. For regular-file moves and Trash, a user may remember an operation-specific parent-folder scope for 15 minutes or the lifetime of the chat until broad access is revoked. Disabling broad access invalidates remembered approvals. No permanent-delete tool is provided.

A current user request that explicitly names a macOS .command launcher is routed to the native workflow, not run_python. The file must be executable and covered by an execution grant. A one-time approval is bound to the canonical path and SHA-256. Terminal opens the exact launcher with normal OS permissions; this is intentionally different from running model-generated code in the network-isolated testing sandbox. The launcher itself may have independent effects and is not automatically approved. PODA subsequently discovers the named running application and requests exact-window authorization. If the application uses a different process name or a browser, the user may need to identify that window. Existing OS permission and input restrictions remain in effect.

### Launch and preflight recovery

Explicit launch requests such as `Open up VJ Studio in ~/Projects/VJ Studio/Start-Mac.command` take the native path, not a browser harness. The launcher remains a separately approved exact local file. After submission, the planner polls for the requested application, and can match the requested name to a window title when a development Electron process advertises only its generic process name. Window content remains inaccessible until the separate exact-window approval. Closed app matching ignores spacing, hyphens and case, supports product names without a version suffix, and supplements standard bundle discovery with local Spotlight metadata. A launch path is tied to the approved bundle identity and revalidated by the native helper. Spotlight-disabled or unindexed apps may still require an explicit launcher or an app in a standard Applications directory.

The driver distinguishes explicit pre-dispatch geometry, busy, stale-preview and occlusion failures from uncertain or partially dispatched input. A confirmed no-input rejection retains the current authorized scope and triggers fresh observation and bounded replanning. Occlusion can request foreground control; explicit approval is required to activate and raise the exact target. The driver continues verifying geometry, current pixels, process identity and occlusion. It does not click through another window or silently replay uncertain writes. If recovery cannot find a safe target, the result remains incomplete and explains the obstruction.


### Project launchers and foreground capture

Explicit requests to open a named project using its .command launcher no longer require a full path if an executable file can be discovered inside a matching project directory covered by an execution grant. Broad local access permits a bounded search of standard user project locations. Discovery uses filenames and actual executable metadata, not source-code examples or test fixtures, and excludes dependency, test, and installer directories or launcher names. Ambiguous candidates require a specific path. Every launcher still requires separate approval bound to its path and content.

For custom-rendered apps, foreground input may be explicitly selected at authorization. The worker prepares the authorized window before capturing a new image in that mode, avoids activating it again when already frontmost, and excludes single-window shadows where supported. Text targets may be reidentified by a unique exact OCR label at the approved location when neighboring pixels change; icon-only and drag actions retain the existing fingerprint checks. Exact window identity, geometry and occlusion checks remain. Two consecutive background preflight failures trigger a foreground-approval checkpoint rather than another identical attempt. The activity sidebar and final failure now show the actual driver rejection rather than only a generic tool exception. Actual event delivery still requires live verification.


### Window identity and occlusion diagnostics

A rejected graphical action now identifies the actual covering WindowServer owner, PID, window ID, layer, coordinates and input mode. A normal-level covering window remains a hard block. For a nonzero-layer overlay, foreground clicks or scrolls may instead use process-targeted delivery only if system-wide Accessibility hit-testing independently resolves the approved exact window; global HID input is never sent through an ambiguous overlay. The driver re-raises the explicitly approved foreground window and bounds repeated foreground occlusion failures. Click events have a short down/up interval. Dispatch is not proof of task completion.

Development Electron apps can be matched through ScreenCaptureKit or Accessibility title metadata and the approved launcher's project-local bundle path, without inspecting window content before authorization. After authorization, PODA requests Electron's documented AXManualAccessibility support to make semantic controls available where implemented. Semantic foreground input requires explicit foreground consent.

### Chat diagnostic export

Every interactive chat has Export chat in its toolbar. The JSON report includes retained messages, the current visible transcript, session-scoped action receipts and proposals, and recorded diagnostic runs. Record diagnostics in Chat Details before reproducing a problem to retain local-model emitted thought text and operational/planner events. The report does not reconstruct hidden model internals, already-pruned messages, screenshots or raw unrecorded tool outputs. Records are bounded to 2 MB and 8,000 events per run and 100 runs overall. Clear diagnostics removes this chat's optional records, and the existing date-based privacy retention applies to them. Export is local and explicitly confirmed; even after best-effort redaction, the JSON may include sensitive chat content and local paths. Review before sharing. No automatic upload is introduced.


### Context recovery and background work discussions

The local inference client measures text prompts using the running GGUF's chat template and tokenizer. It reserves output capacity and can resize the worker within the configured System context limit. Initial HTTP context rejections may be retried once; tools are never replayed. Completed chat diagnostics include actual loaded context size.

Window identity is independent of focus or onscreen eligibility. All capture uses the exact approved bundle, PID and WindowServer ID; ScreenCaptureKit receives a desktop-independent single-window filter. Capture never raises or activates an application, even if a legacy request includes prepare_foreground. Transient failures receive bounded read-only retries; a missing ID requires fresh discovery and approval. No display-wide capture or unrelated window fallback is permitted.

Background input is process-targeted, includes the selected window identifier, and retains fresh geometry, pixel and same-process occlusion checks. Semantic AX actions remain preferred. Foreground input is an explicit, one-action approval, never a persistent window grant. An explicit background-only instruction disables even that fallback for the current grant. A normal installed-app launch requests no activation; an explicitly approved command launcher runs through Terminal with open -g, but third-party launchers or apps may independently activate themselves. Apps may ignore targeted events, refuse background drawing or suspend minimized/hidden surfaces. In those cases an application-specific API or a separate desktop environment may be necessary; generic native control does not guarantee every app can run without focus.

Chat window selection now includes geometry and offscreen status. The chat inspector exposes the actual helper's Accessibility, Screen Recording and PostEvent permission checks and an explicit request-missing-permissions button. macOS still requires the user to grant system permissions; PODA does not circumvent TCC.

Distinct Work Discussions retain separate grants for distinct application processes. Up to four chat runs can be active; inference uses the serialized local worker, and native actions remain serialized. Opening another discussion detaches the viewer. Global Stop Computer Use revokes all native grants.


### Background input and application knowledge (December 2026 revision)

The driver now constructs an AppKit event with the exact approved window number, stamps Quartz and window-relative coordinates, and uses the public process-directed event transport. Window-coordinate stamping uses the optional undocumented CGEventSetWindowLocation symbol, resolved at runtime; there is no duplicate post, focus-record trick, SIP change or TCC bypass. Failure to create a scoped event fails closed rather than using global HID. Drag paths contain a longer down/drag/up sequence. Scoped keyboard navigation and text insertion verify the process's exact AX-focused window; typing also requires a nonsecure AX text control. Unsupported key combinations and inaccessible responders are refused. These paths are best-effort, not universal macOS input isolation.

Foreground input is no longer a default recovery option. It requires an explicit user request and separate one-action approval. Repeated ineffective events terminate with a truthful blocker rather than repeatedly asking for focus. A new user instruction clears obsolete preflight errors. Diagnostic questions do not resume an old mutation.

Known public applications obtain curated official documentation before the first mutation, using direct manual URLs and verified vendor domains. The Internet toggle and no-web instructions are respected. A 24-hour in-process cache prevents duplicate research; explicit user-taught procedure notes are retained in the local database and used only as local context. Unknown/private app names are not sent to external search automatically. This is a deliberate privacy boundary.

The top-bar master auto-approval control is process-local and OFF at restart. It covers new eligible native launch/connect/point/action proposals and approved routine local file-write/edit/worktree proposals. Protected operations (foreground input, arbitrary script execution, destructive operations and external sends/publishing) retain review. Turning it off revokes native delegation; Stop Computer Use also disables it. It does not grant macOS permissions.

The optional VirtualDJ adapter uses the official Network Control extension (VirtualDJ 2023+ Pro). Install/enable that extension in VirtualDJ, then set its port and optional authentication in Computer Use details > VirtualDJ direct local control. PODA verifies the loopback service's identity, keeps authentication in OS Keychain, and uses fixed commands only, never arbitrary scripts or remote hosts. It supports a simple play-a-song objective with a selected local file and an empty deck; checks file identity, loaded deck, playing state and advancing playhead. It refuses to replace unrelated loaded tracks or start competing playback, and does not infer physical audio output. See https://virtualdj.com/wiki/NetworkControlPlugin and https://virtualdj.com/manuals/virtualdj/appendix/vdjscriptverbs.html.

For real receiver-side tests on a dedicated unlocked Mac with the signed helper's TCC permissions, set PODA_NATIVE_LIVE_INPUT_TEST=1 and PODA_NATIVE_TEST_HELPER to its executable, then run tests/test_native_window_discovery.py. The fixture launches two synthetic apps and checks that only the background target receives pointer, drag and key events. Synthetic planner/adapter tests run in the standard macOS workflow. Actual VirtualDJ/Blender/video-editor behavior still requires application-level acceptance testing.

Universal independent input for applications that reject process-targeted events requires a separate desktop or local VM with its own virtual keyboard/pointing devices; such a VM backend is not part of this revision. Do not mistake capture or submitted events for verified control.
