"""Static inventory for dispatch boundaries. Does not prove runtime coverage.

Enumerates direct receipt and tool calls, proposal writers, registered handler
access and direct HTTP connector paths for review. New execute_direct callers
or invocation of the raw registered handler outside its boundary are errors.
"""
from pathlib import Path
import ast
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
DIRECT={"poda_app/agent/router.py","poda_app/agent/tools.py"}
RAW={"poda_app/agent/tools.py"}

def audit(root=ROOT):
    entries=[];violations=[]
    for file in sorted((root/"poda_app").rglob("*.py")):
        rel=file.relative_to(root).as_posix()
        tree=ast.parse(file.read_text(encoding="utf-8"),filename=rel)
        for n in ast.walk(tree):
            if not isinstance(n,ast.Call):continue
            name=ast.unparse(n.func)
            tail=name.split(".")[-1]
            if tail in {"execute_direct","_invoke_handler_impl","open_receipt","bind_proposal","before_dispatch","create_page","guarded_request"} or name in {"tools.execute","spec['handler']"}:
                entries.append({"file":rel,"line":n.lineno,"entry":name})
            if name in {"client.create_page","client.update_page"} and rel!="poda_app/brain/provider_dispatch.py":
                violations.append({"file":rel,"line":n.lineno,"reason":"Raw Notion mutation outside provider boundary"})
            if name in {"apple.send","channel.send"} and rel!="poda_app/connectors/messaging/service.py":
                violations.append({"file":rel,"line":n.lineno,"reason":"Raw message send outside provider boundary"})
            if name.split(".")[0] in {"gmail_imap","native_mail"} and tail in {"send","draft","move","archive","trash","set_flags"} and rel!="poda_app/connectors/email/service.py":
                violations.append({"file":rel,"line":n.lineno,"reason":"Raw mail mutation outside provider boundary"})
            if name in {"fs_tools.fs_write","fs_tools.fs_edit","fs_tools.fs_move","fs_tools.fs_trash","exec_tools.run_python","exec_tools.run_tests","exec_tools.run_npm_script","repository.isolated_worktree","github.publish"}:
                violations.append({"file":rel,"line":n.lineno,"reason":"Raw registered local mutation outside handler dispatch"})
            if name in {"software.install","software.uninstall"} and rel!="poda_app/agent/software_router.py":
                violations.append({"file":rel,"line":n.lineno,"reason":"Unreviewed software installation entry"})
            if name in {"sandbox_files.save","sandbox_files.save_content"} and rel!="poda_app/chat/router.py":
                violations.append({"file":rel,"line":n.lineno,"reason":"Unreviewed workspace artifact entry"})
            if name=="sandbox_files.upload" and rel!="poda_app/agent/sandbox_router.py":
                violations.append({"file":rel,"line":n.lineno,"reason":"Unreviewed workspace upload"})
            if name=="virtualdj_local.play_selected" and rel!="poda_app/computer_use.py":
                violations.append({"file":rel,"line":n.lineno,"reason":"Unreviewed adapter mutation"})
            if tail=="execute_project_confirmation" and rel not in {"poda_app/project_manager/folders.py","poda_app/project_manager/checklists.py"}:
                violations.append({"file":rel,"line":n.lineno,"reason":"Unreviewed project confirmation entry"})
            if name=="unattended.daily" and rel!="poda_app/daily_updates/service.py":
                violations.append({"file":rel,"line":n.lineno,"reason":"Unreviewed unattended schedule entry"})
            if name=="unattended.message" and rel not in {"poda_app/connectors/messaging/remote.py","poda_app/connectors/messaging/chat_commands.py"}:
                violations.append({"file":rel,"line":n.lineno,"reason":"Unreviewed unattended message entry"})
            if name in {"plan_jobs.run_claimed","scheduler.run_claimed"} and rel!="poda_app/brain/progression.py":
                violations.append({"file":rel,"line":n.lineno,"reason":"Scheduled job bypasses shared resource admission"})
            if name=="outcomes.claim_effect" and rel!="poda_app/brain/execution.py":
                violations.append({"file":rel,"line":n.lineno,"reason":"Unbound recovery intent"})
            if name=="outcomes.observe_recovery" and rel!="poda_app/brain/execution.py":
                violations.append({"file":rel,"line":n.lineno,"reason":"Unreviewed outcome observation"})
            if tail=="execute_direct" and rel not in DIRECT:
                violations.append({"file":rel,"line":n.lineno,"reason":"Unreviewed direct typed command entry"})
            if (tail=="_invoke_handler_impl" or name=="spec['handler']") and rel not in RAW:
                violations.append({"file":rel,"line":n.lineno,"reason":"Raw registered handler bypass"})
    return {"entries":entries,"violations":violations,"scope":"Static candidate inventory; direct connector and dynamic call coverage require review"}

if __name__=="__main__":
    result=audit()
    print(json.dumps(result,indent=2))
    sys.exit(1 if result["violations"] else 0)
