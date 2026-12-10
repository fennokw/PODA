"""Optional macOS accessibility bridge, with explicit app/window scope.

No model-supplied AppleScript, shell, global keystrokes or coordinates. All
side effects go through the ordinary agent proposal/receipt pipeline. This
first native adapter intentionally exposes only named accessibility elements.
"""
from __future__ import annotations
import json
import re
import subprocess
import sys
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from ..runtime.db import get_setting, set_setting
from ..brain.provider_dispatch import local_handler,claim_local_effect

router=APIRouter(prefix="/connections/desktop",tags=["desktop"])
KEY="native_desktop_access"
APP=re.compile(r"^[\w .&()+-]{1,80}$",re.UNICODE)

def settings():
    try:
        value=json.loads(get_setting(KEY,"{}"))
    except (ValueError,TypeError):
        value={}
    return {"supported":sys.platform=="darwin","enabled":bool(value.get("enabled")),
            "apps":value.get("apps") or []}

class DesktopSettings(BaseModel):
    enabled: bool=False
    apps: list[str]=Field(default_factory=list,max_length=30)

@router.get("")
def state():
    return settings()

@router.put("")
def configure(req:DesktopSettings):
    apps=list(dict.fromkeys(x.strip() for x in req.apps))
    if any(not APP.fullmatch(x) or x.startswith("-") for x in apps):
        raise HTTPException(422,"Use exact application names, not paths or command-line arguments.")
    if req.enabled and (not apps or sys.platform!="darwin"):
        raise HTTPException(422,"Choose at least one macOS application.")
    set_setting(KEY,json.dumps({"enabled":req.enabled,"apps":apps}))
    return settings()

def available():
    state=settings()
    return bool(state["supported"] and state["enabled"] and state["apps"])

def check(app,window=None):
    state=settings()
    if not state["supported"] or not state["enabled"] or app not in state["apps"]:
        raise PermissionError("Enable this exact application in Files & access → Desktop interaction.")
    if window is not None and (not window.strip() or len(window)>300):
        raise ValueError("Provide an exact, non-empty window title.")

# Constants, never interpolated with model text. Arguments travel separately.
_INSPECT = '''
on run argv
    set appName to item 1 of argv
    tell application "System Events"
        if not (exists application process appName) then error "App is not open"
        tell application process appName
            return name of every window
        end tell
    end tell
end run
'''
_ELEMENTS = '''
on run argv
    set appName to item 1 of argv
    set windowName to item 2 of argv
    set output to {}
    tell application "System Events"
        tell application process appName
            set matches to every window whose name is windowName
            if (count of matches) is not 1 then error "Window not uniquely identified"
            set itemsList to entire contents of item 1 of matches
            repeat with node in itemsList
                try
                    set r to role of node as text
                    if r is in {"AXButton", "AXTextField", "AXTextArea", "AXCheckBox", "AXPopUpButton"} then
                        set n to name of node as text
                        if n is not "" and n is not "missing value" then set end of output to r & ": " & n
                        if (count of output) is greater than or equal to 60 then exit repeat
                    end if
                end try
            end repeat
        end tell
    end tell
    set AppleScript's text item delimiters to linefeed
    return output as text
end run
'''
_ACTION = '''
on run argv
    set appName to item 1 of argv
    set windowName to item 2 of argv
    set elementName to item 3 of argv
    set actionName to item 4 of argv
    set typedText to item 5 of argv
    tell application "System Events"
        tell application process appName
            set matches to every window whose name is windowName
            if (count of matches) is not 1 then error "Window not uniquely identified"
            set targetWindow to item 1 of matches
            set frontmost to true
            delay 0.3
            if not frontmost then error "Approved application could not be brought to the foreground"
            if name of front window is not windowName then error "The approved window is no longer in front"
            if actionName is "minimize" then
                set value of attribute "AXMinimized" of targetWindow to true
                if value of attribute "AXMinimized" of targetWindow is not true then error "Minimize not verified"
                return "Window minimized"
            end if
            set matched to {}
            repeat with node in entire contents of targetWindow
                try
                    set r to role of node as text
                    set n to name of node as text
                    if n is elementName then
                        if actionName is "click" and r is in {"AXButton", "AXCheckBox", "AXPopUpButton"} then
                            set end of matched to contents of node
                        else if actionName is "type" and r is in {"AXTextField", "AXTextArea"} then
                            if subrole of node is not "AXSecureTextField" then set end of matched to contents of node
                        end if
                    end if
                end try
            end repeat
            if (count of matched) is not 1 then error "Named element missing or ambiguous"
            set targetElement to item 1 of matched
            if not frontmost or name of front window is not windowName then error "Window changed before action"
            if actionName is "click" then
                perform action "AXPress" of targetElement
                return "Accessibility press submitted; inspect the resulting state before claiming the requested task completed"
            else if actionName is "type" then
                set value of targetElement to typedText
                if (value of targetElement as text) is not typedText then error "Field value not verified"
                return "Exact text verified in selected field"
            end if
        end tell
    end tell
end run
'''

def _script(source,*args):
    def matches(parent):
        p=parent["args"]
        if source==_INSPECT:return parent["tool"]=="desktop_inspect" and not p.get("window") and args==(p["app"],)
        if source==_ELEMENTS:return parent["tool"]=="desktop_inspect" and args==(p["app"],p.get("window",""))
        if source==_ACTION:return parent["tool"]=="desktop_action" and args==(p["app"],p["window"],p.get("element",""),p["action"],p.get("text",""))
        return False
    claim_local_effect("desktop_script",{"script":source,"args":args},matches,mutating=source==_ACTION)
    check(args[0],args[1] if len(args)>1 else None)
    try:
        result=subprocess.run(["/usr/bin/osascript","-e",source,"--",*args],
                              capture_output=True,text=True,timeout=20,check=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Accessibility operation timed out; inspect the app before retrying.") from exc
    if result.returncode:
        raise RuntimeError("macOS Accessibility/Automation refused the operation or the target changed: "+result.stderr.strip()[:240])
    return result.stdout.strip()

@local_handler("desktop_inspect",mutating=False)
def inspect(app,window=""):
    check(app,window or None)
    data=_script(_ELEMENTS,app,window) if window else _script(_INSPECT,app)
    return {"ok":True,"result":{"app":app,"window":window,"accessible_names":data[:6000]},
            "verification":"Read names from the selected app's accessibility hierarchy."}

@local_handler("desktop_open")
def open_app(app):
    check(app)
    result=subprocess.run(["/usr/bin/open","-a",app],capture_output=True,text=True,timeout=15)
    if result.returncode:
        raise RuntimeError("macOS could not open the selected application.")
    return {"ok":True,"result":{"app":app,"submitted":True,"verified":False},"verification":"macOS accepted the open request; inspect the app to verify its window."}

@local_handler("desktop_action")
def act(app,window,action,element="",text=""):
    check(app,window)
    if action not in {"click","type","minimize"} or (action!="minimize" and not element.strip()) or len(element)>300 or len(text)>4000:
        raise ValueError("Use an exact named element, a supported action and at most 4000 text characters.")
    result=_script(_ACTION,app,window,element,action,text)
    return {"ok":True,"result":{"app":app,"window":window,"action":action,"submitted":True,"verified":action in {"type","minimize"}},"verification":result[:300]}
