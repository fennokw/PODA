"""Tool registry with strict argument validation, receipts, and availability derived from live grants/connectors."""
from __future__ import annotations

import json
from typing import Any, Callable

from ..runtime.db import connect
from . import repository, fs_tools, exec_tools, grants, receipts, code_context, sandbox_files


def _memory_search(query: str, limit: int = 10) -> dict[str, Any]:
    from ..memory.retrieval import recall
    out = recall(query, limit=max(1, min(int(limit), 30)))
    return {"ok": True, "result": {"mode": out.get("mode"), "results": [{k: r.get(k) for k in ("id", "title", "summary", "provenance", "score", "created_at")} for r in out.get("results", [])]},
            "error": None, "verification": f"{len(out.get('results', []))} memories ranked via {out.get('mode')}"}


_ITEM_KEYS = ("summary", "title", "kind", "task_kind", "event_kind", "setup_warnings", "done", "is_deadline", "local_date", "start_time", "end_time", "all_day", "course", "source_name", "commitment", "areas", "import_source", "source_status", "page_id")


def _compact(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep only locally-interpreted fields; raw UTC timestamps are deliberately dropped so the model cannot misread them."""
    return [{k: it.get(k) for k in _ITEM_KEYS if it.get(k) not in (None, "", [], {})} for it in items]


def _notion_query_items(start: str | None = None, end: str | None = None, limit: int = 50) -> dict[str, Any]:
    """Calendar-aware read of the connected Notion database. With start/end (local YYYY-MM-DD) returns interpreted items in local time."""
    try:
        from ..connectors.notion import mapping as notion_mapping  # type: ignore
        from ..connectors.notion.service import query_pages  # type: ignore
    except Exception as exc:
        return {"ok": False, "result": None, "error": f"Notion connector unavailable: {exc}", "verification": "no Notion request made"}
    try:
        from ..connectors.calendar import service as calendars
        if start or end or calendars.config()["provider"] != "notion":
            start = start or notion_mapping.local_day(0)
            end = end or start
            data = calendars.items_between_effective(start, end)
            data["items"] = _compact(data["items"][:max(1, min(int(limit), 200))])
            data["note"] = f"All times are local ({data['time_zone']}). Items marked is_deadline are tasks due that day, regardless of category."
            return {"ok": True, "result": data, "error": None,
                    "verification": f"read {data['count']} selected calendar items dated {start}..{end} (local {data['time_zone']}; date property '{data['mapping']['date']}'{', inferred mapping' if data['mapping']['inferred'] else ''})"}
        pages = query_pages(limit=max(1, min(int(limit), 200)))
        m = notion_mapping.effective_mapping()
        items = _compact([notion_mapping.interpret_item(p, m) for p in pages]) if m else pages
        return {"ok": True, "result": {"count": len(items), "items": items}, "error": None, "verification": f"read {len(items)} live Notion pages (no date filter)"}
    except Exception as exc:
        return {"ok": False, "result": None, "error": str(exc), "verification": "Notion request failed"}


def _notion_agenda(day: str = "today", include_deadlines: bool = True, timezone_name: str = "") -> dict[str, Any]:
    """Agenda for 'today' | 'tomorrow' | 'yesterday' | 'this week' | 'next week' | 'weekend' | YYYY-MM-DD, in local time."""
    try:
        from ..connectors.notion import mapping as notion_mapping  # type: ignore
        zone = {"tz_name": timezone_name} if timezone_name else {}
        start, end = notion_mapping.resolve_day_word(day, **zone)
        from ..connectors.calendar.service import items_between_effective
        data = items_between_effective(start, end, **zone)
    except Exception as exc:
        return {"ok": False, "result": None, "error": str(exc), "verification": "Notion request failed"}
    events = [i for i in data["items"] if not i.get("is_deadline")]
    deadlines = [i for i in data["items"] if i.get("is_deadline")]
    lines = [i["summary"] for i in events] + ([i["summary"] for i in deadlines] if include_deadlines else [])
    covers = f"{day} = {start}" + (f" to {end}" if end != start else "")
    return {"ok": True, "result": {"covers": covers, "agenda_text": "\n".join(lines) or f"Nothing scheduled or due on {covers} — the calendar is clear.",
                                   "events": _compact(events), "deadlines": _compact(deadlines) if include_deadlines else [], "time_zone": data["time_zone"],
                                   "note": "Times are local. Report events/classes with their start–end times and deadlines as 'due <time>'."},
            "error": None, "verification": f"read {data['count']} selected calendar items for {start}..{end} ({len(events)} events, {len(deadlines)} deadlines)"}


def _memory_dive(surface_id: str | None = None, query: str | None = None, limit: int = 6) -> dict[str, Any]:
    from ..memory.surface import dive
    if not surface_id and not query:
        return {"ok": False, "result": None, "error": "provide surface_id or query", "verification": "no lookup performed"}
    out = dive(surface_id=surface_id, query=query, limit=max(1, min(int(limit), 8)))
    n = len(out.get("members", []))
    return {"ok": True, "result": out, "error": None, "verification": f"loaded {n} in-depth exchange(s) from surface {str((out.get('surface') or {}).get('id') or '')[:8] or 'none'}"}



def _list_capabilities() -> dict[str, Any]:
    from ..runtime.capability import manifest
    cap = manifest()
    return {"ok": True, "result": {k: cap[k] for k in ("filesystem", "code", "notion", "calendar", "email", "inference", "offline_mode")}, "error": None, "verification": "live ledger probe"}


def _str(desc: str, **kw: Any) -> dict[str, Any]:
    return {"type": "string", "description": desc, **kw}


def _int(desc: str, lo: int, hi: int) -> dict[str, Any]:
    return {"type": "integer", "description": desc, "minimum": lo, "maximum": hi}


def _bool(desc: str) -> dict[str, Any]:
    return {"type": "boolean", "description": desc}


def _schema(props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOLS: dict[str, dict[str, Any]] = {
    "sandbox_list": {"description": "List files in PODA Sandbox, the app-owned workspace. No user folder grant is needed.", "mutating": False, "requires_confirmation": False, "needs": None,
                     "handler": sandbox_files.sandbox_list, "schema": _schema({}, [])},
    "sandbox_read": {"description": "Read a PODA Sandbox file by its filename. Returns text, editable document source, or base64, and the SHA-256 needed for an edit.", "mutating": False, "requires_confirmation": False, "needs": None,
                     "handler": sandbox_files.sandbox_read, "schema": _schema({"path": _str("Sandbox filename only"), "offset": _int("Use next_offset from the previous read", 0, 24000000)}, ["path"])},
    "sandbox_write": {"description": "Save a file in PODA Sandbox. Use Markdown for PDF or DOCX, CSV for XLSX, plain text for text files, or exact base64 bytes for any binary format. To edit, read first and pass its SHA-256. Use the complete updated content.", "mutating": True, "requires_confirmation": True, "needs": None,
                      "handler": sandbox_files.sandbox_write, "schema": _schema({"path": _str("Sandbox filename only"), "content": _str("Complete file source or base64 bytes"), "encoding": _str("auto (default) or base64"), "expected_sha256": _str("Required to replace an existing file")}, ["path", "content"])},
    "code_context": {"description": "Cortex-style static source symbol/import map for a granted file. Use BEFORE editing to ground code changes. Does not execute the file.", "mutating": False, "requires_confirmation": False, "needs": "fs_read",
                "handler": code_context.inspect_code, "schema": _schema({"path": _str("Exact path to a granted source code file")}, ["path"])},
    "repository_map": {"description": "Map a granted local repository or plain folder. Returns ranked source files, entry points, manifests, symbols and nearby tests. Use before choosing files to read on multi-file coding tasks.", "mutating": False, "requires_confirmation": False, "needs": "fs_read",
                       "handler": repository.map_workspace, "schema": _schema({"root": _str("Absolute path to a granted workspace folder"), "query": _str("Relevant features, filenames, symbols or error text"), "limit": _int("Maximum candidate files to return", 1, 40)}, ["root"])},
    "repository_git_state": {"description": "Inspect local Git HEAD, status and changes for a granted repository or worktree. Requires the existing code execution grant.", "mutating": False, "requires_confirmation": False, "needs": "execute",
                             "handler": repository.git_state, "schema": _schema({"root": _str("Absolute path to an approved Git root")}, ["root"])},
    "repository_worktree": {"description": "Create a detached local Git worktree in a separate folder under the same approved workspace grant. Use the actual base SHA from repository_git_state.", "mutating": True, "requires_confirmation": True, "needs": "execute",
                           "handler": repository.isolated_worktree, "schema": _schema({"root": _str("Absolute path to the granted Git root"), "destination": _str("Absolute path to a sibling worktree folder within the same grant"), "base_sha": _str("Full starting Git commit SHA")}, ["root", "destination", "base_sha"])},
    "fs_list": {"description": "List files and folders inside a granted folder (depth ≤ 2).", "mutating": False, "requires_confirmation": False, "needs": "fs_read",
                "handler": fs_tools.fs_list, "schema": _schema({"path": _str("Absolute path inside a granted folder"), "depth": _int("Recursion depth 0-2", 0, 2)}, ["path"])},
    "fs_read": {"description": "Read a UTF-8 text file inside a granted folder; returns content and sha256.", "mutating": False, "requires_confirmation": False, "needs": "fs_read",
                "handler": fs_tools.fs_read, "schema": _schema({"path": _str("Absolute file path"), "max_bytes": _int("Maximum bytes to return", 1, 200000)}, ["path"])},
    "fs_search": {"description": "Regex search across text files inside a granted folder.", "mutating": False, "requires_confirmation": False, "needs": "fs_read",
                  "handler": fs_tools.fs_search, "schema": _schema({"root": _str("Folder to search"), "pattern": _str("Python regular expression"), "glob": _str("Glob filter, default **/*"), "max_results": _int("Max hits", 1, 200)}, ["root", "pattern"])},
    "fs_write": {"description": "Create a text file inside a folder granted edit access. Refuses to overwrite unless overwrite=true.", "mutating": True, "requires_confirmation": True, "needs": "fs_write",
                 "handler": fs_tools.fs_write, "schema": _schema({"path": _str("Absolute file path to create"), "content": _str("Full UTF-8 file content"), "overwrite": _bool("Allow replacing an existing file (a backup is kept)")}, ["path", "content"])},
    "fs_edit": {"description": "Replace an exact text span in a file after validating its sha256 (read the file first).", "mutating": True, "requires_confirmation": True, "needs": "fs_write",
                "handler": fs_tools.fs_edit, "schema": _schema({"path": _str("Absolute file path"), "expected_sha256": _str("sha256 returned by fs_read"), "old_text": _str("Exact text to replace"), "new_text": _str("Replacement text"), "replace_all": _bool("Replace every occurrence")}, ["path", "expected_sha256", "old_text", "new_text"])},
    "fs_move": {"description": "Move or rename a file within granted folders.", "mutating": True, "requires_confirmation": True, "needs": "fs_write",
                "handler": fs_tools.fs_move, "schema": _schema({"src": _str("Source path"), "dst": _str("Destination path")}, ["src", "dst"])},
    "fs_trash": {"description":"Move one regular file to recoverable macOS Trash. Requires approval; never permanently deletes files.", "mutating": True, "requires_confirmation": True, "needs": "fs_write", "handler": fs_tools.fs_trash, "schema": _schema({"path": _str("Exact regular file path")}, ["path"])},
    "run_python": {"description": "Run a Python script or snippet inside a folder granted execute access; returns real exit code and bounded output.", "mutating": True, "requires_confirmation": True, "needs": "execute",
                   "handler": exec_tools.run_python, "schema": _schema({"cwd": _str("Working directory inside an execute-enabled grant"), "path": _str("Script path (optional if code given)"), "code": _str("Inline Python code (optional if path given)"),
                                                                       "args": {"type": "array", "items": {"type": "string"}, "description": "Arguments"}, "timeout": _int("Seconds", 1, 120)}, ["cwd"])},
    "run_tests": {"description": "Run pytest inside a folder granted execute access.", "mutating": True, "requires_confirmation": True, "needs": "execute",
                  "handler": exec_tools.run_tests, "schema": _schema({"cwd": _str("Project directory"), "args": {"type": "array", "items": {"type": "string"}, "description": "pytest args"}, "timeout": _int("Seconds", 1, 120)}, ["cwd"])},
    "run_npm_script": {"description": "Run an exact existing npm script in a granted JavaScript or TypeScript workspace. Returns real exit code and bounded output from the regular execution sandbox.", "mutating": True, "requires_confirmation": True, "needs": "execute",
                       "handler": exec_tools.run_npm_script, "schema": _schema({"cwd": _str("Approved workspace folder with package.json"), "script": _str("Exact existing named script, for example test, lint or build"), "timeout": _int("Seconds", 1, 120)}, ["cwd", "script"])},
    "memory_search": {"description": "Search PODA's local Brain knowledge (hybrid lexical + semantic).", "mutating": False, "requires_confirmation": False, "needs": None,
                      "handler": _memory_search, "schema": _schema({"query": _str("Search text"), "limit": _int("Max results", 1, 30)}, ["query"])},
    "memory_dive": {"description": "Read the full question→response exchanges stored inside one surface memory (by surface_id, or the best surface for a query). Use when a surface memory is relevant but too compressed.",
                    "mutating": False, "requires_confirmation": False, "needs": None, "handler": _memory_dive,
                    "schema": _schema({"surface_id": _str("Surface memory id (from recalled memories)"), "query": _str("Topic to look up when no surface_id is known"), "limit": _int("Max exchanges", 1, 8)}, [])},
    "notion_query_items": {"description": "Read the selected calendar (Notion, PODA local or Google)/task database. Pass start and end as local YYYY-MM-DD to get events, classes, and deadlines in local time (Canvas due times are converted from UTC).", "mutating": False, "requires_confirmation": False, "needs": "notion_read",
                           "handler": _notion_query_items, "schema": _schema({"start": _str("Local date lower bound YYYY-MM-DD"), "end": _str("Local date upper bound YYYY-MM-DD"), "limit": _int("Max items", 1, 200)}, [])},
    "notion_agenda": {"description": "Agenda from the selected calendar (Notion, PODA local or Google) for a day word: today, tomorrow, yesterday, this week, next week, weekend, or YYYY-MM-DD. Returns events/classes with local times and deadlines separately. Use this for 'what do I have on…' questions.", "mutating": False, "requires_confirmation": False, "needs": "notion_read",
                      "handler": _notion_agenda, "schema": _schema({"day": _str("today | tomorrow | yesterday | this week | next week | weekend | YYYY-MM-DD"), "include_deadlines": _bool("Include homework/test due items"), "timezone_name": _str("Optional IANA timezone for the agenda")}, ["day"])},
    "list_capabilities": {"description": "Return PODA's live verified capability state.", "mutating": False, "requires_confirmation": False, "needs": None,
                          "handler": _list_capabilities, "schema": _schema({}, [])},
}

# Connector-provided tools plug in here without editing this file. A connector module exposes `TOOLS` (same shape as
# above) and `NEEDS`: {need_key: (predicate(snapshot_or_None) -> bool, reason_when_unavailable)}.
EXTENSION_NEEDS: dict[str, tuple[Any, str]] = {}


def register_extension(extra_tools: dict[str, dict[str, Any]], needs: dict[str, tuple[Any, str]] | None = None) -> None:
    for name, spec in extra_tools.items():
        TOOLS[name] = spec
    for key, value in (needs or {}).items():
        EXTENSION_NEEDS[key] = value


def _load_extensions() -> None:
    try:
        from ..connectors.email import tools as email_tools  # optional; connector may not be installed yet
        register_extension(getattr(email_tools, "TOOLS", {}), getattr(email_tools, "NEEDS", {}))
    except Exception:
        pass
    from ..connectors import research
    from ..connectors.github import service as github
    from ..security import egress
    register_extension({
        "github_repo_map": {"description": "Read a map and pinned commit for the configured GitHub repository. Fill repo with the exact connected owner/name.", "mutating": False, "requires_confirmation": False, "needs": "github_read",
            "handler": github.map_tree, "schema": _schema({"repo": _str("Connected owner/name"), "query": _str("Relevant terms"), "ref": _str("Optional branch or commit; default is repository default branch")}, ["repo"])},
        "github_read_file": {"description": "Read a text file from the connected GitHub repo at the pinned commit.", "mutating": False, "requires_confirmation": False, "needs": "github_read",
            "handler": github.read_file, "schema": _schema({"repo": _str("Connected owner/name"), "path": _str("Repository-relative file path"), "ref": _str("Exact commit SHA from github_repo_map")}, ["repo", "path", "ref"])},
        "github_pull_context": {"description": "Read a GitHub pull request from the connected repo.", "mutating": False, "requires_confirmation": False, "needs": "github_read",
            "handler": github.pull_context, "schema": _schema({"repo": _str("Connected owner/name"), "number": _int("Pull request number", 1, 100000000)}, ["repo", "number"])},
        "github_publish_patch": {"description": "Publish user-authorized text file changes on a new poda/ branch and open a draft PR against the pinned base. The proposal contains the full files. Use only when the user explicitly requests publishing to GitHub. This tool performs no test execution.", "mutating": True, "requires_confirmation": True, "needs": "github_write",
            "handler": github.publish, "schema": _schema({"repo": _str("Connected owner/name"), "base": _str("Base branch"), "expected_base": _str("Pinned full SHA from github_repo_map"), "branch": _str("New branch named poda/<short-name>"), "title": _str("Reviewable PR and commit title"), "changes": {"type": "array", "items": _schema({"path": _str("Repo-relative path"), "content": _str("Complete new file text")}, ["path", "content"]), "description": "One to twelve changed text files"}}, ["repo", "base", "expected_base", "branch", "title", "changes"])},
    }, {
        "github_read": (lambda _: bool(github.status()["repo"]) and not egress.offline_mode(), "Connect GitHub in Files & access and enable online tools."),
        "github_write": (lambda _: bool(github.status()["repo"]) and github.status()["write"] and not egress.offline_mode(), "Enable writes for the connected GitHub repository while online."),
    })
    register_extension({
        "web_read": {"description": "Open an explicitly requested or relevant public HTTPS source. Returns the final URL and exact text excerpts. Use for evidence and versioned docs.", "mutating": False, "requires_confirmation": False, "needs": "public_web",
            "handler": research.read, "schema": _schema({"url": _str("Public HTTPS source URL"), "topic": _str("Question or relevant terms to select passages")}, ["url"])},
        "web_weather": {"description": "Get a real public forecast for a city the user names; specify the requested city, not private coordinates or an address. Returns location and dated forecast. No search key required.", "mutating": False, "requires_confirmation": False, "needs": "public_web",
            "handler": research.weather, "schema": _schema({"city": _str("Public city name, e.g. Boston"), "days": _int("Forecast days starting today", 1, 7)}, ["city"])},
        "web_search": {"description": "Search the public internet when requested. Use a minimal public query and never include private content or credentials. Open the main results for evidence.", "mutating": False, "requires_confirmation": False, "needs": "public_search",
            "handler": research.search, "schema": _schema({"query": _str("Public search terms"), "limit": _int("Results to return", 1, 8)}, ["query"])},
    }, {
        "public_web": (lambda _: research.status()["enabled"] and not egress.offline_mode(), "Enable public web in Files & access and turn off offline mode."),
        "public_search": (lambda _: research.status()["enabled"] and (research.status().get("provider","free")!="brave" or research.status()["search"]) and not egress.offline_mode(), "Enable public web; use free discovery, local SearXNG or an optional configured Brave key."),
    })
    from .. import computer_use
    register_extension({
        "desktop_native_discover":{"description":"List running app identities, not contents.","mutating":False,"requires_confirmation":False,"needs":"native_driver",
            "handler":computer_use.chat_discover,"schema":_schema({},[])},
        "desktop_native_find_window":{"description":"Match a user-named app against local window-title metadata after launching; never inspect window content.","mutating":False,"requires_confirmation":False,"needs":"native_driver","handler":computer_use.chat_find_window,"schema":_schema({"label":_str("Requested application name"),"project_root":_str("Approved launcher project folder, if applicable")},["label"])},
        "desktop_native_windows":{"description":"List exact window IDs and display titles for an app.","mutating":False,"requires_confirmation":False,"needs":"native_driver",
            "handler":computer_use.chat_windows,"schema":_schema({"bundle":_str("Bundle id"),"pid":_int("Process ID",1,2147483647)},["bundle","pid"])},
        "desktop_native_installed":{"description":"List installed local application identities.","mutating":False,"requires_confirmation":False,"needs":"native_driver","handler":computer_use.chat_installed,"schema":_schema({},[])},
        "desktop_native_launch_script":{"description":"Open an exact user-approved macOS .command launcher in Terminal; not a general shell. Verify the application afterward.","mutating":True,"requires_confirmation":True,"needs":"native_driver","handler":computer_use.chat_launch_script,"schema":_schema({"path":_str("Exact launcher path"),"sha256":_str("Reviewed launcher SHA-256"),"ticket":_str("One-time approval ticket")},["path","sha256","ticket"])},
        "desktop_native_launch":{"description":"Open the explicitly approved installed application.","mutating":True,"requires_confirmation":True,"needs":"native_driver","handler":computer_use.chat_launch,"schema":_schema({"bundle":_str("Bundle identifier"),"label":_str("App name"),"path":_str("Discovered application bundle path"),"ticket":_str("One-time local approval ticket")},["bundle","label","ticket"])},
        "desktop_native_connect":{"description":"Request permission to inspect and operate one exact window in this chat.","mutating":True,"requires_confirmation":True,"needs":"native_driver",
            "handler":computer_use.chat_connect,"schema":_schema({"bundle":_str("Bundle id"),"pid":_int("Process ID",1,2147483647),"window":_str("Window ID"),"mode":{"type":"string","enum":["observe","edit","graphical"]},"objective":_str("User objective"),"label":_str("Window title"),"ticket":_str("One-time local approval ticket")},["bundle","pid","window","mode","objective","label","ticket"])},
        "desktop_native_visual":{"description":"Locally inspect the authorized graphical window and suggest one action.","mutating":False,"requires_confirmation":False,"needs":"native_session",
            "handler":computer_use.chat_visual,"schema":_schema({"objective":_str("User objective"),"read_only":_bool("Observe without proposing changes")},["objective"])},
        "desktop_native_point":{"description":"Execute an individually approved point from the exact local vision observation.","mutating":True,"requires_confirmation":True,"needs":"native_session",
            "handler":computer_use.chat_point,"schema":_schema({"scope":_str("Session ID"),"visual_id":_str("Visual observation ID"),"x":{"type":"number"},"y":{"type":"number"},"reason":_str("Visible control and expected outcome"),"gesture":_str("click, double_click, drag, scroll, key or type"),"x2":{"type":"number"},"y2":{"type":"number"},"delta":{"type":"integer"},"key":_str("Scoped key name"),"text":_str("Text to enter into the verified focused nonsecure control")},["scope","visual_id","x","y","reason","gesture"])},
        "desktop_native_virtualdj_prepare":{"description":"Read selected local media and empty deck from the explicitly configured VirtualDJ adapter.","mutating":False,"requires_confirmation":False,"needs":"native_session","handler":computer_use.chat_virtualdj_prepare,"schema":_schema({"scope":_str("Authorized VirtualDJ scope")},["scope"])},
        "desktop_native_virtualdj_verify":{"description":"Verify playback of the exact previously authorized local track.","mutating":False,"requires_confirmation":False,"needs":"native_session","handler":computer_use.chat_virtualdj_verify,"schema":_schema({"scope":_str("Authorized scope"),"deck":_int("Deck",1,2),"track_hash":_str("Selected track hash")},["scope","deck","track_hash"])},
        "desktop_native_virtualdj_play":{"description":"Load the selected local track to an empty deck and verify playback through the configured VirtualDJ loopback adapter.","mutating":True,"requires_confirmation":True,"needs":"native_session","handler":computer_use.chat_virtualdj_play,"schema":_schema({"scope":_str("Authorized scope"),"deck":_int("Empty deck",1,2),"track_hash":_str("Selected track hash"),"ticket":_str("Exact one-time approval")},["scope","deck","track_hash","ticket"])},
        "desktop_native_observe":{"description":"Inspect the active, explicitly authorized PODA Native window and get snapshot/element identifiers. Only use when the user requests computer interaction.","mutating":False,"requires_confirmation":False,"needs":"native_session",
            "handler":computer_use.chat_observe,"schema":_schema({},[])},
        "desktop_native_action":{"description":"Propose one scoped native action on the observed snapshot. User approval is required. Use action_name press or set_text, with exact identifiers from desktop_native_observe.","mutating":True,"requires_confirmation":True,"needs":"native_session",
            "handler":computer_use.chat_action,"schema":_schema({"scope":_str("Authorized native session identifier"),"snapshot":_str("Exact snapshot identifier"),"element":_str("Observed element id"),"action_name":{"type":"string","enum":["press","set_text"]},"text":_str("Exact replacement text for set_text")},["scope","snapshot","element","action_name"])}
    },{"native_session":(lambda _:computer_use.active_session() is not None,"Authorize a window in chat first."),
       "native_driver":(lambda _:computer_use.binary() is not None,"Install the packaged macOS native driver.")})
    from ..connectors import desktop_access
    register_extension({
        "desktop_inspect":{"description":"Read window names or named accessible elements of an explicitly granted macOS app. Only for user-requested UI interaction.","mutating":False,"requires_confirmation":False,"needs":"native_desktop",
            "handler":desktop_access.inspect,"schema":_schema({"app":_str("Exact granted app name"),"window":_str("Exact window title; omit to list windows")},["app"])},
        "desktop_open":{"description":"Open an explicitly granted application. Always needs interactive approval.","mutating":True,"requires_confirmation":True,"needs":"native_desktop",
            "handler":desktop_access.open_app,"schema":_schema({"app":_str("Exact granted app name")},["app"])},
        "desktop_action":{"description":"Click a uniquely named accessible button, replace a uniquely named non-secure text field, or minimize a specific foreground window. Inspect first. Always requires interactive approval.","mutating":True,"requires_confirmation":True,"needs":"native_desktop",
            "handler":desktop_access.act,"schema":_schema({"app":_str("Exact granted app name"),"window":_str("Exact foreground window title"),"action":{"type":"string","enum":["click","type","minimize"]},"element":_str("Exact accessibility name, except minimize"),"text":_str("Exact text for field replacement")},["app","window","action"])}
    },{"native_desktop":(lambda _:desktop_access.available(),"Enable named apps in Files & access → Desktop interaction (macOS only).")})
    from ..connectors.messaging import tools as messaging_tools
    register_extension(messaging_tools.TOOLS, messaging_tools.NEEDS)
    from ..workload import tools as workload_tools
    register_extension(workload_tools.TOOLS)
    from ..project_manager import tools as project_tools
    register_extension(project_tools.TOOLS)
    from ..connectors.calendar.service import create_calendar_event, update_calendar_event, archive_calendar_event, read_calendar_event
    register_extension({'notion_calendar_read':{'description':'Read an exact event from the currently authorized calendar, with explicit provider and destination identity.','mutating':False,'requires_confirmation':False,'needs':'notion_read','handler':read_calendar_event,'schema':_schema({'provider':_str('local, google or notion'),'data_source_id':_str('Exact calendar destination ID'),'page_id':_str('Exact event ID')},['provider','data_source_id','page_id'])}})
    register_extension({"notion_calendar_create":{
        "description":"Create one future event in the selected calendar (Notion, PODA local or Google). Requires approval in chat; unattended only for a schedule explicitly authorized to create calendar entries. Times must include UTC offset. Never invent an event.",
        "mutating":True,"requires_confirmation":True,"needs":"notion_insert",
        "handler":create_calendar_event,
        "schema":_schema({"title":_str("Event title"),"start":_str("ISO 8601 datetime with timezone offset"),
            "end":_str("Optional ISO 8601 end datetime with offset"),"notes":_str("Optional details"),
            "commitment":_str("Optional commitment; omit to use a temporary default"),"area":_str("Optional area/category; omit to use a temporary default")},["title","start"])}
    })
    register_extension({
        "notion_calendar_update":{"description":"Update title and/or date of a selected-calendar event by page ID; confirmation is required outside explicitly authorized automation.","mutating":True,"requires_confirmation":True,"needs":"notion_update",
           "handler":update_calendar_event,"schema":_schema({"page_id":_str("Existing Notion page ID"),"title":_str("Optional title"),"start":_str("Optional timezone-aware ISO date"),"end":_str("Optional timezone-aware end"),"commitment":_str("Optional new commitment"),"area":_str("Optional new area/category"),"completed":_bool("Tasks only: mark any Notion task completed; false reopens it. Task kind is just a label. Do not complete events."),"task_kind":_str("Notion tasks only: existing Task kind option; empty string clears it"),"event_kind":_str("Notion events only: existing Event kind option; empty string clears it")},["page_id"])},
        "notion_calendar_archive":{"description":"Archive a selected-calendar event by page ID; confirmation is required outside explicitly authorized automation.","mutating":True,"requires_confirmation":True,"needs":"notion_archive",
           "handler":archive_calendar_event,"schema":_schema({"page_id":_str("Existing Notion page ID")},["page_id"])}
    })
    from ..daily_updates import tools as daily_tools
    register_extension(daily_tools.TOOLS)


_TYPE_MAP = {"string": str, "integer": int, "boolean": bool, "array": list, "object": dict, "number": (int,float)}


class ToolValidationError(ValueError):
    pass


def validate_args(name: str, args: Any) -> dict[str, Any]:
    spec = TOOLS.get(name)
    if not spec:
        raise ToolValidationError(f"Unknown tool: {name}")
    if args is None:
        args = {}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError as exc:
            raise ToolValidationError(f"Arguments are not valid JSON: {exc}")
    if not isinstance(args, dict):
        raise ToolValidationError("Arguments must be an object")
    schema = spec["schema"]
    props = schema["properties"]
    unknown = set(args) - set(props)
    if unknown:
        raise ToolValidationError(f"Unknown argument(s) for {name}: {sorted(unknown)}")
    for req in schema["required"]:
        if req not in args or args[req] in (None, ""):
            raise ToolValidationError(f"Missing required argument '{req}' for {name}")
    clean: dict[str, Any] = {}
    for key, value in args.items():
        if value is None:
            continue
        expected = _TYPE_MAP[props[key]["type"]]
        if props[key]["type"]=="number" and (isinstance(value,bool) or not isinstance(value,(int,float)) or not __import__("math").isfinite(value)):
            raise ToolValidationError(f"Argument '{key}' must be a finite number")
        if expected is int and isinstance(value, bool):
            raise ToolValidationError(f"Argument '{key}' must be an integer")
        if expected is int and isinstance(value, str) and value.strip().lstrip("-").isdigit():
            value = int(value)
        if expected is bool and isinstance(value, str) and value.lower() in {"true", "false"}:
            value = value.lower() == "true"
        if not isinstance(value, expected):
            raise ToolValidationError(f"Argument '{key}' must be {props[key]['type']}")
        if expected is int:
            # Deterministic clamping: small local models often pass 0 or huge limits; ranges are safety bounds, not intent.
            lo, hi = props[key].get("minimum"), props[key].get("maximum")
            if lo is not None and value < lo:
                if key in schema["required"]:
                    raise ToolValidationError(f"Argument '{key}' must be at least {lo}")
                continue  # junk like max_bytes=0 → fall back to the handler default
            if hi is not None and value > hi:
                value = hi
        if expected is list:
            item_type = props[key].get("items", {}).get("type", "string")
            item_class = _TYPE_MAP[item_type]
            if not all(isinstance(item, item_class) for item in value):
                raise ToolValidationError(f"Argument '{key}' must contain only {item_type} values")
        clean[key] = value
    return clean


def availability(snapshot: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    fs = grants.filesystem_capability()
    notion = (snapshot or {}).get("calendar", {}).get("tool_access") or (snapshot or {}).get("notion") or {}
    if snapshot is None:
        from ..connectors.calendar import service as calendars
        notion = calendars.capability()
    out = {}
    for name, spec in TOOLS.items():
        need = spec["needs"]
        if need is None:
            ok, reason = True, "always available"
        elif need == "fs_read":
            ok, reason = fs["general_user_file_read"], "requires a file or folder grant"
        elif need == "fs_write":
            ok, reason = fs["general_user_file_edit"], "requires a file or folder granted edit or temp access"
        elif need == "execute":
            ok, reason = fs["code_execution"], "requires a grant with execution allowed"
        elif need == "notion_read":
            ok, reason = bool(notion.get("can_read_content")), "requires read access to the selected calendar"
        elif need in {"notion_insert", "notion_update", "notion_archive"}:
            permission = "can_insert_content" if need == "notion_insert" else "can_update_content"
            ok = bool(notion.get(permission) and (need == "notion_archive" or notion.get("mapping_active")))
            reason = "requires write access to the selected calendar" + (" and a saved mapping" if need != "notion_archive" else "")
        elif need in EXTENSION_NEEDS:
            predicate, why = EXTENSION_NEEDS[need]
            try:
                ok = bool(predicate(snapshot))
            except Exception:
                ok = False
            reason = why
        else:
            ok, reason = False, "unknown prerequisite"
        out[name] = {"available": bool(ok), "reason": "available" if ok else reason}
    return out


def model_tool_specs(snapshot: dict[str, Any] | None = None, only_available: bool = True) -> list[dict[str, Any]]:
    avail = availability(snapshot)
    specs = []
    for name, spec in TOOLS.items():
        if only_available and not avail[name]["available"]:
            continue
        specs.append({"type": "function", "function": {"name": name, "description": spec["description"], "parameters": spec["schema"]}})
    return specs


def describe(snapshot: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    avail = availability(snapshot)
    return [{"name": n, "description": s["description"], "parameters": s["schema"], "requires_confirmation": s["requires_confirmation"], "mutating": s["mutating"], **avail[n]} for n, s in TOOLS.items()]


def summarize_args(name: str, args: dict[str, Any]) -> str:
    parts = []
    for k, v in args.items():
        text = v if isinstance(v, str) else json.dumps(v)
        if k in {"content", "code", "new_text", "old_text"}:
            text = f"<{len(str(v))} chars>"
        parts.append(f"{k}={str(text)[:80]}")
    return f"{name}(" + ", ".join(parts) + ")"


def _target_of(name: str, args: dict[str, Any]) -> str | None:
    for key in ("path", "root", "cwd", "src", "repo", "query"):
        if key in args:
            return str(args[key])[:300]
    return None


def execute(name: str, args: Any, approved: bool = False, session_id: str | None = None) -> dict[str, Any]:
    """Validate → receipt → run → verify. Mutating tools require explicit approval."""
    try:
        clean = validate_args(name, args)
    except ToolValidationError as exc:
        rid = receipts.open_receipt(name, None, {"raw_args": str(args)[:500]}, approved, session_id)
        receipt = receipts.close_receipt(rid, "blocked", "argument validation failed", error=str(exc))
        return {"receipt": receipt, "result": {"ok": False, "result": None, "error": str(exc), "verification": "not executed"}}
    spec = TOOLS[name]
    rid = receipts.open_receipt(name, _target_of(name, clean), clean, approved, session_id)
    if spec["mutating"] and not approved:
        receipt = receipts.close_receipt(rid, "blocked", "awaiting explicit user approval", error="mutating tool requires approval")
        return {"receipt": receipt, "result": {"ok": False, "result": None, "error": "mutating tool requires approval", "verification": "not executed"}}
    if name.startswith("desktop_native_"):
        # Do not invoke unrelated connector capability probes for a local task.
        predicate,reason=EXTENSION_NEEDS[spec["needs"]]
        avail={"available":bool(predicate(None)),"reason":reason}
    else:
        avail = availability()[name]
    if not avail["available"]:
        receipt = receipts.close_receipt(rid, "blocked", "prerequisite missing", error=avail["reason"])
        return {"receipt": receipt, "result": {"ok": False, "result": None, "error": avail["reason"], "verification": "not executed"}}
    # Check before checkpoint reuse as well as before actual dispatch.
    from ..brain import execution
    from contextlib import closing
    with closing(connect()) as db:
        reason=execution.check_dispatch(db,rid,name,spec["mutating"],clean)
    if reason:
        receipt=receipts.close_receipt(rid,"blocked","No handler dispatched",error=reason)
        return {"receipt":receipt,"result":{"ok":False,"result":None,"error":reason,"verification":"not executed"}}
    from ..brain import unattended
    reason=unattended.authorize_call(name,clean,spec["mutating"])
    if reason:
        receipt=receipts.close_receipt(rid,"blocked","Unattended grant denied",error=reason)
        return {"receipt":receipt,"result":{"ok":False,"result":None,"error":reason,"verification":"not executed"}}
    from ..daily_updates import checkpoints
    active = checkpoints.ACTIVE.get()
    if active and session_id == "daily-" + active[0]:
        # Checkpoint the full receipt/result, not just the external handler.
        # The original receipt is closed in the invoke helper below.
        return checkpoints.execute(active, name, clean, spec["mutating"],
                                   lambda: _invoke_handler(name, clean, spec, rid),
                                   unused_receipt=rid)
    if name.startswith("desktop_native_"):
        from ..computer_use import CHAT_SCOPE
        token=CHAT_SCOPE.set(session_id)
        try:
            return _invoke_handler(name, clean, spec, rid)
        finally:
            CHAT_SCOPE.reset(token)
    return _invoke_handler(name, clean, spec, rid)


def execute_direct(name,args,approved=False,session_id=None,objective_id=None):
    """Structured interactive UI entry, not a model-callable tool."""
    from ..brain.execution import direct_scope
    try:
        from contextlib import nullcontext
        from ..connectors.calendar import service as calendar
        destination=calendar.bound(calendar.binding()) if name in {"notion_calendar_create","notion_calendar_update","notion_calendar_archive"} else nullcontext()
        with direct_scope(name,args,session_id,objective_id),destination:
            return execute(name,args,approved=approved,session_id=session_id)
    except ToolValidationError:
        # Invalid arguments are still recorded as blocked by the normal validator.
        return execute(name,args,approved=approved,session_id=session_id)


def _invoke_handler(name, clean, spec, rid):
    from ..brain import execution
    from contextlib import closing
    with execution.arbitration(name) as acquired:
        if not acquired:
            reason="A conflicting operation is already accessing this resource domain. Reinspect before retrying."
        else:
            from ..brain import unattended
            reason=unattended.authorize_call(name,clean,spec["mutating"])
            if not reason:
                with closing(connect()) as db,db:
                    reason=execution.before_dispatch(db,rid,name,spec["mutating"],clean)
        if reason:
            receipt=receipts.close_receipt(rid,"blocked","No handler dispatched",error=reason)
            return {"receipt":receipt,"result":{"ok":False,"result":None,"error":reason,"verification":"not executed"}}
        from ..brain.provider_dispatch import handler_invocation
        with handler_invocation(rid,name,clean,spec["mutating"]):
            response=_invoke_handler_impl(name,clean,spec,rid)
        with closing(connect()) as db,db:
            execution.observe(db,rid,name,clean,response["result"],spec["mutating"])
        return response


def _invoke_handler_impl(name, clean, spec, rid):
    try:
        result = spec["handler"](**clean)
    except PermissionError as exc:
        result = {"ok": False, "result": None, "error": str(exc), "verification": "blocked by grant policy"}
    except Exception as exc:
        result = {"ok": False, "result": None, "error": f"{exc.__class__.__name__}: {exc}", "verification": "tool raised an exception"}
    from contextlib import closing
    with closing(connect()) as db:
        uncertain=db.execute("""SELECT 1 FROM brain_provider_dispatches p JOIN action_receipts r ON p.receipt_id=r.id
                                WHERE p.parent_receipt_id=? AND r.outcome IN ('running','unverified') LIMIT 1""",(rid,)).fetchone()
    from ..brain.outcomes import mutation_result_matches
    with closing(connect()) as db:
        mismatch=bool(spec["mutating"] and result.get("ok") and mutation_result_matches(db,rid,result) is False)
    if mismatch:
        result={**result,"ok":False,"error":"Exact materialized file readback differs from intended bytes","verification":"Readback mismatch"}
        outcome="unverified"
    elif uncertain:
        result={**result,"ok":False,"error":result.get("error") or "Provider effect unverified; inspect before retrying.","verification":"Provider effect unverified"}
        outcome="unverified"
    elif spec["mutating"] and isinstance(result.get("result"),dict) and (result["result"].get("timed_out") or (result.get("ok") and result["result"].get("verified") is False and not result["result"].get("submitted"))):
        outcome="unverified"
    elif result.get("ok"):
        observation=result.get("result") or {}
        submitted=name in {"desktop_native_action","desktop_native_point","desktop_native_launch_script","desktop_native_launch","desktop_action","desktop_open"} and isinstance(observation,dict) and observation.get("submitted") and not observation.get("verified")
        outcome = "submitted" if submitted else "succeeded"
    elif "No active grant" in str(result.get("error") or "") or "blocked by grant" in str(result.get("verification") or ""):
        outcome = "blocked"
    else:
        outcome = "failed"
    # Native window values and images must never enter persistent receipt details.
    if name in {"desktop_native_virtualdj_prepare","desktop_native_virtualdj_verify","desktop_native_observe","desktop_native_visual","desktop_native_windows","desktop_native_discover","desktop_native_installed","desktop_native_find_window"}:
        metadata={"local_observation":True}
        if name=="desktop_native_find_window":
            matches=(result.get("result") or {}).get("apps",[])
            metadata["match_count"]=len(matches)
            metadata["matched_identities"]=[{"bundle":a.get("bundle"),"pid":a.get("pid"),"window":a.get("matched_window",{}).get("id")} for a in matches[:12]]
        detail=json.dumps(metadata)
        receipt=receipts.close_receipt(rid,outcome,result.get("verification"),detail=detail,error=result.get("error"))
        return {"receipt":receipt,"result":result}
    detail = json.dumps({k: v for k, v in (result.get("result") or {}).items() if k not in {"content", "entries", "hits", "stdout", "stderr", "pages"}} if isinstance(result.get("result"), dict) else result.get("result"), default=str)[:3000]
    receipt = receipts.close_receipt(rid, outcome, result.get("verification"), detail=detail, error=result.get("error"))
    return {"receipt": receipt, "result": result}


_load_extensions()
