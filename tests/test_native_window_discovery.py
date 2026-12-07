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
