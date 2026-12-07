"""Real macOS WindowServer regression, using only a synthetic untitled window.

Does not grant TCC permissions, capture a user's desktop or inject input.
"""
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import time

import pytest

@pytest.mark.skipif(sys.platform!="darwin",reason="Requires macOS WindowServer")
def test_untitled_custom_window_is_discovered_by_window_id(tmp_path):
    helper=os.getenv("PODA_NATIVE_TEST_HELPER")
    if not helper:
        pytest.skip("Run with the packaged PODA native helper")
    app=tmp_path/"PODAUntitledFixture.app"
    contents=app/"Contents"
    executable=contents/"MacOS"/"PODAUntitledFixture"
    executable.parent.mkdir(parents=True)
    bundle="org.example.poda.native.fixture"
    (contents/"Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier":bundle,"CFBundleName":"PODAUntitledFixture","CFBundleExecutable":executable.name,"CFBundlePackageType":"APPL","NSHighResolutionCapable":True}))
    source=tmp_path/"Fixture.swift"
    source.write_text("""
import AppKit
let app=NSApplication.shared
app.setActivationPolicy(.regular)
let window=NSWindow(contentRect:NSRect(x:80,y:80,width:460,height:300),styleMask:[.borderless],backing:.buffered,defer:false)
window.title=""
window.backgroundColor=NSColor.systemBlue
window.isReleasedWhenClosed=false
window.orderFrontRegardless()
app.activate(ignoringOtherApps:true)
app.run()
""")
    subprocess.run(["/usr/bin/xcrun","swiftc",str(source),"-o",str(executable)],check=True,timeout=60)
    proc=subprocess.Popen([str(executable)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        def request(payload):
            run=subprocess.run(["/usr/bin/sandbox-exec","-p","(version 1) (allow default) (deny network*)",helper],
                input=json.dumps(payload),text=True,capture_output=True,timeout=15)
            return json.loads(run.stdout)
        found=[]
        for _ in range(20):
            assert proc.poll() is None,"Synthetic window app exited."
            response=request({"op":"windows","bundle":bundle,"pid":proc.pid})
            found=response.get("result",{}).get("windows",[])
            if any(w["id"].startswith("cg:") for w in found):
                break
            time.sleep(.4)
        assert any(w["id"].startswith("cg:") and w["title"] for w in found),found
        window=next(w for w in found if w["id"].startswith("cg:"))
        # Observe the already selected identity without requesting permissions,
        # changing focus, capturing pixels, or posting any input.
        observed=request({"op":"observe","bundle":bundle,"pid":proc.pid,"window":window["id"],"mode":"observe"})
        assert observed.get("ok"),observed
        assert observed["result"]["window"]==window["id"]
        assert observed["result"]["graphical"] is True
    finally:
        proc.terminate()
        try: proc.wait(timeout=5)
        except subprocess.TimeoutExpired: proc.kill();proc.wait()

@pytest.mark.skipif(sys.platform!="darwin" or os.getenv("PODA_NATIVE_LIVE_INPUT_TEST")!="1",
                    reason="Opt-in on a dedicated unlocked Mac with native helper TCC grants")
def test_real_background_pointer_and_keyboard_receiver(tmp_path):
    """Ground-truth fixture, never targets the user's actual application."""
    helper=os.getenv("PODA_NATIVE_TEST_HELPER")
    if not helper:pytest.skip("Set PODA_NATIVE_TEST_HELPER to the signed helper")
    def request(payload):
        response=subprocess.run(["/usr/bin/sandbox-exec","-p","(version 1) (allow default) (deny network*)",helper],
            input=json.dumps(payload),text=True,capture_output=True,timeout=25)
        result=json.loads(response.stdout)
        assert result.get("ok"),result
        return result["result"]
    permissions=request({"op":"status"})
    if not all(permissions.get(k) for k in ("screen_recording","post_events","trusted")):
        pytest.skip("Grant Screen Recording, Accessibility and input-event permission to the real helper")
    code=tmp_path/"Receiver.swift"
    code.write_text("""
import AppKit
import Foundation
let out=URL(fileURLWithPath:CommandLine.arguments[1])
final class Surface:NSView {
    override var acceptsFirstResponder:Bool {true}
    override func acceptsFirstMouse(for event:NSEvent?)->Bool {true}
    func record(_ line:String) {
        let old=(try? String(contentsOf:out,encoding:.utf8)) ?? ""
        try? (old+line+"\\n").write(to:out,atomically:true,encoding:.utf8)
    }
    override func mouseDown(with event:NSEvent) {record("down")}
    override func mouseDragged(with event:NSEvent) {record("drag")}
    override func mouseUp(with event:NSEvent) {record("up")}
    override func keyDown(with event:NSEvent) {record("key")}
}
let app=NSApplication.shared
app.setActivationPolicy(.regular)
let window=NSWindow(contentRect:NSRect(x:80,y:80,width:460,height:300),styleMask:[.titled,.closable],backing:.buffered,defer:false)
window.title="PODA native receiver fixture"
window.isReleasedWhenClosed=false
let view=Surface(frame:window.contentView!.bounds)
view.wantsLayer=true
view.layer?.backgroundColor=NSColor.systemBlue.cgColor
window.contentView=view
window.makeKeyAndOrderFront(nil)
window.makeFirstResponder(view)
app.activate(ignoringOtherApps:true)
app.run()
""")
    processes=[]
    try:
        for name,bundle in (("Target","org.example.poda.receiver"),("Foreground","org.example.poda.foreground")):
            contents=tmp_path/(name+".app")/"Contents"
            exe=contents/"MacOS"/name
            exe.parent.mkdir(parents=True)
            (contents/"Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier":bundle,"CFBundleName":name,"CFBundleExecutable":name,"CFBundlePackageType":"APPL"}))
            subprocess.run(["/usr/bin/xcrun","swiftc",str(code),"-o",str(exe)],check=True,timeout=60)
            log=tmp_path/(name+".log")
            proc=subprocess.Popen([str(exe),str(log)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            processes.append((proc,bundle,log))
            time.sleep(1.0)
        target,bundle,log=processes[0]
        front,front_bundle,front_log=processes[1]
        found=request({"op":"windows","bundle":bundle,"pid":target.pid})["windows"]
        window=next(w for w in found if w["id"].startswith("cg:"))
        scope={"bundle":bundle,"pid":target.pid,"window":window["id"]}
        assert request({"op":"observe",**scope})["frontmost"] is False
        def point(action,x=.5,y=.5,**extra):
            shot=request({"op":"capture",**scope})
            def tile(a,b):return shot["tiles"][min(15,int(b*16))*16+min(15,int(a*16))]
            if action=="drag":extra["end_patch"]=tile(extra["x2"],extra["y2"])
            result=request({"op":"point",**scope,"geometry":shot["geometry"],"x":x,"y":y,
                            "patch":tile(x,y),"action":action,"delegated":True,"foreground":False,**extra})
            assert result["submitted"] and not result["verified"]
            assert request({"op":"observe",**scope})["frontmost"] is False
        point("click")
        time.sleep(.3)
        assert "down" in log.read_text() and "up" in log.read_text()
        point("drag",x=.3,y=.5,x2=.6,y2=.6)
        time.sleep(.3)
        assert "drag" in log.read_text()
        point("key",key="space")
        time.sleep(.3)
        assert "key" in log.read_text()
        assert not front_log.exists(),"Input was misdirected to the foreground fixture."
    finally:
        for proc,_,_ in reversed(processes):
            proc.terminate()
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
