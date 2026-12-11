"""Explicit UI-controlled master approval, process-local and OFF on restart.

It applies only to new proposals in interactive chats. It cannot manufacture
grants, approve foreground input, or override a tool's native validations.
"""
from threading import RLock

_LOCK=RLock()
_enabled=False
_generation=0

def state():
    with _LOCK:
        return {"enabled":_enabled,"generation":_generation}

def set_enabled(enabled):
    global _enabled,_generation
    with _LOCK:
        _enabled=bool(enabled)
        _generation+=1
        result={"enabled":_enabled,"generation":_generation}
    if not enabled:
        from .. import computer_use
        computer_use.revoke_delegations()
    return result

# Local operations only. Destructive actions, arbitrary script execution,
# credential/security changes and external communications retain review.
# Explicitly requested and granted .command launchers are not arbitrary scripts.
LOCAL_TOOLS={"sandbox_write","fs_write","fs_edit","repository_worktree"}

def permits(proposal):
    if not state()["enabled"] or not proposal or proposal.get("status")!="pending":
        return False
    owner=proposal.get("session_id")
    if not owner or owner.startswith("daily-"):
        return False
    plan=proposal.get("plan") or {}
    if plan.get("brain_replan"):return False
    steps=plan.get("steps") or []
    if not steps or any(step.get("foreground_required") for step in steps):
        return False
    if plan.get("native"):
        if len(steps)!=1:
            return False
        from .. import computer_use as native
        step=steps[0]
        args=step.get("args",{})
        name=step.get("tool")
        if name in {"desktop_native_launch","desktop_native_connect"}:
            return bool(args.get("ticket") and args.get("bundle") not in native._DELEGATION_BLOCKED_APPS
                        and args.get("bundle") not in native.TCC_BUNDLES)
        if name=="desktop_native_launch_script":
            # The user explicitly requested this exact launcher or named project.
            # Its one-use ticket, execution grant and hash are rechecked by the handler.
            objective=plan.get("message","")
            if not (args.get("ticket") and args.get("sha256")): return False
            if native.launcher_request(objective) or native.project_launcher_name(objective): return True
            # An explicit request to open a named app also authorizes its unique
            # discovered startup entry point in a matching, execution-granted project.
            # Never authorize an incidental app name or arbitrary shell command.
            from pathlib import Path
            target=native.explicit_launch_target(objective)
            path=Path(args.get("path",""))
            root=path.parent.parent if path.parent.name=="scripts" else path.parent
            return bool(target and native.project_folder_matches(target,root.name))
        from .verification_capabilities import master_approval
        scope=native.active_session(owner)
        if scope and scope.get("bundle") not in native._DELEGATION_BLOCKED_APPS and scope.get("bundle") not in native.TCC_BUNDLES:
            if master_approval(name,scope,args):
                return True
        return native.delegation_allowed(owner,step,plan.get("message",""),master=True)
    return all(step.get("tool") in LOCAL_TOOLS for step in steps)

def permits_step(proposal,step,generation):
    now=state()
    if not now["enabled"] or now["generation"]!=generation:
        return False
    copy={**proposal,"status":"pending","plan":{**proposal["plan"],"steps":[step]}}
    return permits(copy)
