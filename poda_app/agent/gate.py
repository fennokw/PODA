"""Pre-model action gate and intent classification.

Separates informational questions ("What can you do with files?") from side-effect requests
("Create test.py on my Desktop"). Side effects are either routed to real tools (when a grant/
connector permits) or answered with a truthful blocker — never role-played by the model.
"""
from __future__ import annotations

import re
from typing import Any

from ..chat.artifacts import external_destination, requested_name

from ..brain.routing import is_capability_query, requested_action_intents

def extract_path_hint(text: str) -> str | None:
    m = re.search(r"((?:~|/Users)/[^\s'\"`]+)", text)
    if m:
        return m.group(1)
    if re.search(r"\bdesktop\b", text, re.I):
        return "~/Desktop"
    if re.search(r"\bdocuments\b", text, re.I):
        return "~/Documents"
    return None


def extract_filename_hint(text: str) -> str | None:
    quoted = re.search(r"[`'\"“”‘’]([^`'\"“”‘’]{1,120}\.[A-Za-z0-9]{1,8})[`'\"“”‘’]", text)
    if quoted:
        return quoted.group(1).strip()
    m = re.search(r"\b([\w\-. ]{1,80}\.(?:py|txt|md|json|js|ts|html|css|csv|sh|yaml|yml|toml))\b", text)
    return m.group(1).strip() if m else None


def unsupported_action_response(message: str, cap: dict[str, Any], *, sandbox_target: bool = False, intents=None) -> str | None:
    """Return a truthful blocker when a requested side effect has no real tool behind it. None means proceed."""
    intents = requested_action_intents(message) if intents is None else set(intents)
    if sandbox_target and not external_destination(message):
        intents -= {"file_create", "file_edit", "file_read"}
    if not intents:
        return None
    fs = cap.get("filesystem", {})
    blockers: list[str] = []
    for intent in sorted(intents):
        if intent == "file_create" and not fs.get("general_user_file_create"):
            blockers.append("save files outside PODA Sandbox (the destination needs a folder grant with edit access)")
        elif intent == "file_edit" and not fs.get("general_user_file_edit"):
            blockers.append("edit or move user files (no folder has been granted edit access)")
        elif intent == "file_read" and not fs.get("general_user_file_read"):
            blockers.append("read user files (no folder has been granted)")
        elif intent == "file_delete":
            blockers.append("delete user files (deletion is not an available tool)")
        elif intent == "code_execute" and not (cap.get("code", {}).get("can_execute_user_code") or cap.get("filesystem", {}).get("code_execution")):
            blockers.append("execute code (no granted folder allows execution)")
        elif intent == "email_send" and not cap.get("email", {}).get("can_send"):
            blockers.append("send email (sending is disabled until you enable it per account in the Mail screen)")
        elif intent == "email_modify" and not cap.get("email", {}).get("can_modify_mailbox"):
            blockers.append("modify the mailbox (no mail account with edit permission is connected)")
        elif intent == "email_read" and not (cap.get("email", {}).get("can_read") or cap.get("email", {}).get("can_read_without_credentials_in_request")):
            blockers.append("read your inbox (no mail account is connected in the Mail screen)")
        elif intent == "calendar_write" and not cap.get("calendar", {}).get("chat_can_execute_writes"):
            if cap.get("calendar", {}).get("can_write_calendar"):
                blockers.append("write to Notion from chat yet — write permission is verified but no schema mapping has been saved in the Notion Mapper")
            else:
                blockers.append("create or modify Notion/calendar entries (Notion is not connected with verified write access)")
        elif intent == "calendar_read" and not cap.get("calendar", {}).get("can_read_calendar"):
            blockers.append("read your selected calendar (not connected)")
    if not blockers:
        return None
    unique = list(dict.fromkeys(blockers))
    extra = ""
    if any(i.startswith("file_") or i == "code_execute" for i in intents):
        extra = " Use Files & Agent to grant the specific path. You can create or edit a copy in PODA Sandbox without granting an external path."
    return ("I can't do that in the current verified state. The runtime ledger says I cannot " + "; ".join(unique) + "." + extra +
            " Nothing was created, changed, sent, or executed.")


def capability_answer(cap: dict[str, Any]) -> str:
    models = cap["inference"].get("models") or []
    fs = cap.get("filesystem", {})
    notion = cap.get("calendar", {}).get("tool_access") or cap.get("notion", {})
    lines = ["Current verified PODA state (refreshed from the runtime, not inferred):", ""]
    lines.append(f"- **llama.cpp:** {'reachable' if cap['inference'].get('reachable') else 'not reachable'}. Installed: {', '.join(models[:8]) or 'none detected'}.")
    if fs.get("granted_roots"):
        lines.append("- **Files:** granted paths — " + "; ".join(f"`{r['path']}` ({r['mode']}{', can run Python' if r.get('allow_execute') else ''})" for r in fs["granted_roots"]) + ". Nothing outside these is accessible. Every write produces a receipt.")
    else:
        lines.append("- **Files:** Grant a file or folder in Files & Agent to enable scoped tools.")
    lines.append("- **Chat downloads:** I can create, edit, and download files in PODA Sandbox without an external grant, including PDF, Word, and Excel exports.")
    lines.append("- **Code:** I can write code in chat." + (" I can run Python inside granted folders that allow execution." if cap.get("code", {}).get("can_execute_user_code") else " I cannot execute code or shell commands right now."))
    em = cap.get("email", {})
    if em.get("can_read"):
        accts = ", ".join(f"{a.get('account_name')} ({a.get('address_masked')}; {'read+edit' if a.get('allow_modify') else 'read only'}{', send enabled' if a.get('allow_send') else ''})" for a in em.get("accounts", []))
        lines.append(f"- **Mail:** connected via {', '.join(em.get('providers') or ['connected provider'])} — {accts}. I can list, search, and read messages" + ("; mark, flag, archive, move, and draft where edits are allowed" if em.get("can_modify_mailbox") else "") + ("; sending is enabled with per-message confirmation." if em.get("can_send") else "; sending is off."))
    else:
        last_email = em.get("last_successful_preview_account")
        lines.append("- **Mail:** no account is connected yet (connect an account in the Mail screen). The legacy arbitrary-host IMAP preview is retired." + (f" Last request-scoped preview: {last_email}." if last_email else ""))
    if notion.get("connected"):
        lines.append(f"- **Selected calendar:** {notion.get('status')} to '{notion.get('database_title') or notion.get('database_id')}' in workspace {notion.get('workspace_name') or 'unknown'}. "
                     f"Read {'verified' if notion.get('can_read_content') else 'unverified'}; insert {'verified' if notion.get('can_insert_content') else 'unverified'}; update {'verified' if notion.get('can_update_content') else 'unverified'}; "
                     f"schema mapping {'saved' if notion.get('mapping_active') else 'not saved'}. The token stays in the operating system credential store.")
    else:
        lines.append("- **Calendar:** not connected. I can extract event candidates from text but cannot read or write your Notion database.")
    lines.append(f"- **Memory:** local Single Brain with {cap['memory']['memory_nodes']} memory nodes; encrypted at rest: {'yes' if cap['memory'].get('encrypted_at_rest') else 'no'}. Every chat turn I can recall is a visible node in the Memory Web.")
    lines.append(f"- **Projects:** priority engine active with {cap['projects']['projects_tracked']} tracked projects.")
    lines.append(f"- **Network:** local-only. Offline mode {'on' if cap.get('offline_mode') else 'off'}; connector traffic uses per-service host allowlists; no cloud models or telemetry.")
    return "\n".join(lines)
