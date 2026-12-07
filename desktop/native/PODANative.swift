// PODA Native: scoped public Apple APIs, plus optional window-coordinate SPI.
// Private coordinate SPI is dynamically resolved; no focus tricks or permission bypass.
// Design references: Cua Driver's isolated worker and OpenComputer's semantic,
// non-focus-stealing actions. No third-party runtime, HTTP, or telemetry.
import Foundation
import AppKit
import ApplicationServices
import CryptoKit
import ScreenCaptureKit
import Vision
import CoreGraphics
import Darwin

struct DriverError: Error { let message: String; init(_ s: String) { message = s } }
func fail(_ s: String) throws -> Never { throw DriverError(s) }
func attr(_ e: AXUIElement, _ key: String) -> CFTypeRef? {
    var value: CFTypeRef?
    guard AXUIElementCopyAttributeValue(e, key as CFString, &value) == .success else { return nil }
    return value
}
func string(_ e: AXUIElement, _ key: String) -> String {
    (attr(e,key) as? String ?? "").prefix(240).description
}
func elements(_ e: AXUIElement, _ key: String) -> [AXUIElement] {
    attr(e,key) as? [AXUIElement] ?? []
}
func sha(_ s: Data) -> String { SHA256.hash(data:s).map { String(format:"%02x",$0) }.joined() }
func output(_ object: [String:Any]) {
    if let bytes = try? JSONSerialization.data(withJSONObject:object,options:[.sortedKeys]) {
        FileHandle.standardOutput.write(bytes)
    }
}
func digest(_ object: Any) throws -> String {
    sha(try JSONSerialization.data(withJSONObject:object,options:[.sortedKeys]))
}
struct Node { let element: AXUIElement; let data: [String:Any] }
let allowedRoles = Set(["AXButton","AXCheckBox","AXRadioButton","AXTextField","AXTextArea","AXPopUpButton","AXStaticText","AXMenuButton","AXSlider","AXTab","AXRow","AXCell"])
func collect(_ root: AXUIElement) -> [Node] {
    var result: [Node] = []
    var visited = 0
    func walk(_ e: AXUIElement, _ path: String, _ depth: Int) {
        guard depth <= 14, visited < 600, result.count < 100 else { return }
        visited += 1
        let role = string(e,"AXRole"), sub = string(e,"AXSubrole")
        let title = string(e,"AXTitle"), desc = string(e,"AXDescription")
        if sub == "AXSecureTextField" || role == "AXSecureTextField" ||
            (title + " " + desc).range(of:"password|passcode|secret|token|credential",options:[.regularExpression,.caseInsensitive]) != nil { return }
        if allowedRoles.contains(role) {
            var actions: CFArray?
            _ = AXUIElementCopyActionNames(e,&actions)
            var writable: DarwinBoolean = false
            _ = AXUIElementIsAttributeSettable(e,"AXValue" as CFString,&writable)
            let value = attr(e,"AXValue")
            // Values are bounded and local. A full value is hashed for stale-write checks.
            let raw = value as? String ?? (value as? NSNumber)?.stringValue ?? ""
            let enabled = (attr(e,"AXEnabled") as? NSNumber)?.boolValue ?? false
            result.append(Node(element:e,data:["id":path,"role":role,"title":title,"description":desc,
                "value":String(raw.prefix(600)), "value_hash":sha(Data(raw.utf8)),
                "enabled":enabled,"writable":writable.boolValue,"actions":actions as? [String] ?? []]))
        }
        for (i,c) in elements(e,"AXChildren").prefix(100).enumerated() {
            walk(c,path + "." + String(i),depth+1)
        }
    }
    walk(root,"0",0)
    return result
}
struct GraphicalWindow {
    let id: CGWindowID
    let pid: pid_t
    let title: String
    let bounds: CGRect
    let layer: Int
    let ownerName: String
}
func graphicalWindows(_ pid: pid_t? = nil, hitTest: Bool = false, includeOffscreen: Bool = false) -> [GraphicalWindow] {
    // Identity and visibility are different. Only hit testing needs the onscreen list.
    let options: CGWindowListOption = includeOffscreen ? [.optionAll,.excludeDesktopElements] : [.optionOnScreenOnly,.excludeDesktopElements]
    guard let entries=CGWindowListCopyWindowInfo(options,kCGNullWindowID) as? [[String:Any]] else { return [] }
    let all: [GraphicalWindow] = entries.compactMap { entry in
        guard let owner=(entry[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value,
              pid == nil || owner == pid,
              let id=(entry[kCGWindowNumber as String] as? NSNumber)?.uint32Value,
              let raw=entry[kCGWindowBounds as String] as? NSDictionary,
              let bounds=CGRect(dictionaryRepresentation:raw as CFDictionary),
              bounds.width >= (hitTest ? 1 : 100),bounds.height >= (hitTest ? 1 : 70),
              (hitTest || (entry[kCGWindowLayer as String] as? NSNumber)?.intValue==0),
              ((entry[kCGWindowAlpha as String] as? NSNumber)?.doubleValue ?? 1)>0 else { return nil }
        return GraphicalWindow(id:id,pid:owner,title:entry[kCGWindowName as String] as? String ?? "",bounds:bounds,layer:(entry[kCGWindowLayer as String] as? NSNumber)?.intValue ?? 0,ownerName:entry[kCGWindowOwnerName as String] as? String ?? "unknown")
    }
    if !all.isEmpty || pid==nil || hitTest {return all}
    // Some custom-rendered apps publish their main surface at a nonzero
    // layer. Admit only a substantial visible window belonging to that PID.
    return graphicalWindows(pid,hitTest:true,includeOffscreen:includeOffscreen).filter{$0.bounds.width>=240 && $0.bounds.height>=160}
}
// The same exact-window resolver is used by observation, capture and input.
func exactWindow(_ pid:pid_t,_ id:CGWindowID)->GraphicalWindow? {
    let raw=CGWindowListCopyWindowInfo([.optionAll,.excludeDesktopElements],kCGNullWindowID) as? [[String:Any]] ?? []
    guard let entry=raw.first(where:{($0[kCGWindowNumber as String] as? NSNumber)?.uint32Value==id &&
                                    ($0[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value==pid}),
          let rect=entry[kCGWindowBounds as String] as? NSDictionary,
          let bounds=CGRect(dictionaryRepresentation:rect as CFDictionary) else{return nil}
    return GraphicalWindow(id:id,pid:pid,title:entry[kCGWindowName as String] as? String ?? "",
                           bounds:bounds,layer:(entry[kCGWindowLayer as String] as? NSNumber)?.intValue ?? 0,
                           ownerName:entry[kCGWindowOwnerName as String] as? String ?? "unknown")
}
func axBounds(_ e: AXUIElement) -> CGRect? {
    guard let p=attr(e,"AXPosition"),let s=attr(e,"AXSize"),
          CFGetTypeID(p)==AXValueGetTypeID(),CFGetTypeID(s)==AXValueGetTypeID() else { return nil }
    var point=CGPoint.zero,size=CGSize.zero
    guard AXValueGetValue(p as! AXValue,.cgPoint,&point),AXValueGetValue(s as! AXValue,.cgSize,&size) else{return nil}
    return CGRect(origin:point,size:size)
}
func axIdentity(_ e:AXUIElement)->String {
    let b=axBounds(e)
    return sha(Data("\(string(e,"AXTitle"))|\(String(describing:b))".utf8))
}
func matchesAX(_ e:AXUIElement,_ w:GraphicalWindow)->Bool {
    guard let b=axBounds(e) else { return false }
    return abs(b.minX-w.bounds.minX)<3 && abs(b.minY-w.bounds.minY)<3 &&
           abs(b.width-w.bounds.width)<3 && abs(b.height-w.bounds.height)<3
}
// A WindowServer bounding box is not necessarily an interactive surface.
// Only use this alternative for nonzero-layer overlays, and only with
// independent system-wide hit-testing and exact window identity.
func accessibilityHitsWindow(_ p:CGPoint,_ w:GraphicalWindow)->Bool {
    guard AXIsProcessTrusted() else{return false}
    var hit:AXUIElement?
    let system=AXUIElementCreateSystemWide()
    AXUIElementSetMessagingTimeout(system,0.7)
    guard AXUIElementCopyElementAtPosition(system, Float(p.x), Float(p.y), &hit) == AXError.success,
          let e = hit else { return false }
    var owner:pid_t=0
    guard AXUIElementGetPid(e, &owner) == AXError.success,
          owner == w.pid else { return false }
    let ax=AXUIElementCreateApplication(w.pid)
    AXUIElementSetMessagingTimeout(ax,0.7)
    let candidates=elements(ax,"AXWindows").filter{matchesAX($0,w)}
    guard candidates.count==1 else{return false}
    if CFEqual(e,candidates[0]) {return true}
    guard let value=attr(e,"AXWindow"),CFGetTypeID(value)==AXUIElementGetTypeID() else{return false}
    return CFEqual(value,candidates[0])
}
func geometry(_ w:GraphicalWindow)->String {
    sha(Data("\(w.pid):\(w.id):\(w.bounds.minX):\(w.bounds.minY):\(w.bounds.width):\(w.bounds.height)".utf8))
}
@MainActor func windowImage(_ w:GraphicalWindow) async throws -> CGImage {
    guard #available(macOS 14.0, *) else { try fail("Window previews require macOS 14 or later.") }
    guard CGPreflightScreenCaptureAccess() else { try fail("Allow Screen Recording for PODA in System Settings before capturing a window.") }
    let content=try await SCShareableContent.excludingDesktopWindows(true,onScreenWindowsOnly:false)
    guard let selected=content.windows.first(where:{$0.windowID==w.id && $0.owningApplication?.processID==w.pid}) else { try fail("ScreenCaptureKit does not expose this authorized window for capture. It may be minimized or not rendered; no input sent.") }
    let filter=SCContentFilter(desktopIndependentWindow:selected)
    let conf=SCStreamConfiguration()
    let scale=min(1.0,1200.0/max(max(selected.frame.width,selected.frame.height),1))
    conf.width=max(1,Int(selected.frame.width*scale))
    conf.height=max(1,Int(selected.frame.height*scale))
    conf.showsCursor=false
    if #available(macOS 14.2, *) { conf.ignoreShadowsSingleWindow=true }
    return try await SCScreenshotManager.captureImage(contentFilter:filter,configuration:conf)
}
let tileCount=16
func tileSignature(_ image:CGImage,_ col:Int,_ row:Int)->Data? {
    guard (0..<tileCount).contains(col),(0..<tileCount).contains(row) else{return nil}
    let left=image.width*col/tileCount, top=image.height*row/tileCount
    let right=image.width*(col+1)/tileCount,bottom=image.height*(row+1)/tileCount
    guard let tile=image.cropping(to:CGRect(x:left,y:top,width:right-left,height:bottom-top)),
          let ctx=CGContext(data:nil,width:8,height:8,bitsPerComponent:8,bytesPerRow:32,space:CGColorSpaceCreateDeviceRGB(),bitmapInfo:CGImageAlphaInfo.premultipliedLast.rawValue) else{return nil}
    ctx.interpolationQuality = .medium
    ctx.draw(tile,in:CGRect(x:0,y:0,width:8,height:8))
    guard let bytes=ctx.data else{return nil}
    return Data(bytes:bytes,count:256)
}
func tileIndex(_ x:Double,_ y:Double)->Int {
    min(tileCount-1,Int(y*Double(tileCount)))*tileCount+min(tileCount-1,Int(x*Double(tileCount)))
}
func patchMatches(_ image:CGImage,_ x:Double,_ y:Double,_ expected:String)->Bool {
    let i=tileIndex(x,y)
    guard let before=Data(base64Encoded:expected),let after=tileSignature(image,i%tileCount,i/tileCount),before.count==after.count,before.count==256 else{return false}
    let differences=zip(before,after).map{abs(Int($0.0)-Int($0.1))}
    let average=Double(differences.reduce(0,+))/Double(differences.count)
    return average<=8 && differences.filter{$0>35}.count<=20
}
func recognizedRegions(_ image:CGImage)->[[String:Any]] {
    let recognition=VNRecognizeTextRequest()
    recognition.recognitionLevel = .fast
    try? VNImageRequestHandler(cgImage:image,options:[:]).perform([recognition])
    let regions:[[String:Any]]=(recognition.results ?? []).prefix(120).compactMap { observation in
        guard let text=observation.topCandidates(1).first?.string else {return nil}
        let bounds=observation.boundingBox
        return ["text":text,"x":Double(bounds.minX),"y":Double(1-bounds.maxY),
                "w":Double(bounds.width),"h":Double(bounds.height)]
    }
    return regions
}
func stableTextAnchor(_ image:CGImage,_ req:[String:Any],_ x:Double,_ y:Double)->Bool {
    guard let anchor=req["anchor"] as? [String:Any],let label=anchor["text"] as? String,
          label.trimmingCharacters(in:.whitespacesAndNewlines).count>=3,
          let ax=anchor["x"] as? Double,let ay=anchor["y"] as? Double,
          abs(ax-x)<0.001,abs(ay-y)<0.001 else {return false}
    let matches=recognizedRegions(image).filter{r in
        guard let text=r["text"] as? String,let rx=r["x"] as? Double,let ry=r["y"] as? Double,
              let rw=r["w"] as? Double,let rh=r["h"] as? Double else{return false}
        return text==label && x>=rx && x<=rx+rw && y>=ry && y<=ry+rh && abs(x-(rx+rw/2))<0.015 && abs(y-(ry+rh/2))<0.015
    }
    return matches.count==1
}
@MainActor func capture(_ w:GraphicalWindow) async throws -> [String:Any] {
    let image=try await windowImage(w)
    guard let png=NSBitmapImageRep(cgImage:image).representation(using:.png,properties:[:]),png.count<=2_500_000 else { try fail("Window image exceeds preview size.") }
    let regions=recognizedRegions(image)
    let lines=regions.compactMap{$0["text"] as? String}
    return ["image":png.base64EncodedString(),"ocr":lines.joined(separator:"\n").prefix(4000).description,"ocr_regions":regions,
            "width":image.width,"height":image.height,"window":"cg:"+String(w.id),"geometry":geometry(w),
            "tiles":(0..<(tileCount*tileCount)).map{tileSignature(image,$0%tileCount,$0/tileCount)?.base64EncodedString() ?? ""}]
}
// CGEventPostToPid alone may deliver an event with no window-local position.
 // Stamp coordinates using an optional OS symbol; keep the public per-PID
 // transport and never double-post an event or simulate a global hardware click.
private typealias SetWindowLocation = @convention(c) (CGEvent, CGPoint) -> Void
private let windowLocationSPI: SetWindowLocation? = {
    guard let handle=dlopen(nil, RTLD_LAZY),
          let symbol=dlsym(handle,"CGEventSetWindowLocation") else {return nil}
    return unsafeBitCast(symbol,to:SetWindowLocation.self)
}()
private func stampWindow(_ event:CGEvent,_ w:GraphicalWindow,_ p:CGPoint) {
    event.location=p
    if let field=CGEventField(rawValue:51) {
        event.setIntegerValueField(field,value:Int64(w.id))
    }
    event.setIntegerValueField(.mouseEventWindowUnderMousePointer,value:Int64(w.id))
    event.setIntegerValueField(.mouseEventWindowUnderMousePointerThatCanHandleThisEvent,value:Int64(w.id))
    windowLocationSPI?(event,CGPoint(x:p.x-w.bounds.minX,y:p.y-w.bounds.minY))
    event.timestamp=DispatchTime.now().uptimeNanoseconds
}
@MainActor func pointer(_ req:[String:Any],_ w:GraphicalWindow,_ app:NSRunningApplication) async throws -> [String:Any] {
    // Background input is process-targeted regardless of per-action approval.
    // Both paths verify the exact window and current control pixels.
    let delegated=req["delegated"] as? Bool == true
    let foreground=req["foreground"] as? Bool == true && !delegated
    guard req["geometry"] as? String == geometry(w),
          let x=req["x"] as? Double,let y=req["y"] as? Double,
          x.isFinite,y.isFinite,x>0.01,x<0.99,y>0.01,y<0.99 else {try fail("NO_INPUT_RETRY:geometry: Window geometry changed or point is outside the safe interior.")}
    let gesture=req["action"] as? String ?? ""
    guard ["click","double_click","drag","scroll","key","type"].contains(gesture),
          let patch=req["patch"] as? String else{try fail("Unsupported or unreviewed graphical action.")}
    let endX=req["x2"] as? Double ?? x, endY=req["y2"] as? Double ?? y
    guard endX.isFinite,endY.isFinite,endX>0.01,endX<0.99,endY>0.01,endY<0.99 else{try fail("Drag endpoint is outside the safe interior.")}
    func mouseHeld()->Bool {
        CGEventSource.buttonState(.hidSystemState,button:.left) || CGEventSource.buttonState(.hidSystemState,button:.right)
    }
    // The click approving an action can still be physically down. Wait briefly
    // rather than failing an otherwise valid approval. Movement is not a conflict.
    func waitForRelease() async throws {
        for _ in 0..<30 {
            if !mouseHeld() { return }
            try await Task.sleep(nanoseconds:100_000_000)
        }
        try fail("NO_INPUT_RETRY:busy: Mouse button is still held. No input sent.")
    }
    if !delegated || NSWorkspace.shared.frontmostApplication?.processIdentifier==w.pid {
        try await waitForRelease()
    }
    func screenPoint(_ nx:Double,_ ny:Double)->CGPoint {
        CGPoint(x:w.bounds.minX+nx*w.bounds.width,y:w.bounds.minY+ny*w.bounds.height)
    }
    let point = screenPoint(x, y)
    if foreground {
        if NSWorkspace.shared.frontmostApplication?.processIdentifier != w.pid { _=app.activate(options: []) }
        // Raise only the approved window when AX can map it unambiguously.
        if AXIsProcessTrusted() {
            let ax=AXUIElementCreateApplication(w.pid)
            let candidates=elements(ax,"AXWindows").filter{matchesAX($0,w)}
            if candidates.count==1 { _=AXUIElementPerformAction(candidates[0],kAXRaiseAction as CFString) }
        }
        try await Task.sleep(nanoseconds:500_000_000)
        try await waitForRelease()
    }
    func inputSafe()->Bool {
        let focused=NSWorkspace.shared.frontmostApplication?.processIdentifier==w.pid
        return (!foreground || focused) && (!focused || !mouseHeld())
    }
    guard inputSafe(),
          let fresh=exactWindow(w.pid,w.id),geometry(fresh)==geometry(w) else{try fail("NO_INPUT_RETRY:geometry: Target window changed or is in use. No input sent.")}
    let freshImage=try await windowImage(fresh)
    // Animated neighboring pixels can change without moving a text control.
    // Accept a uniquely reidentified OCR anchor at the exact approved point,
    // never an arbitrary new position or a different window.
    guard patchMatches(freshImage,x,y,patch) ||
          (["click","double_click"].contains(gesture) && stableTextAnchor(freshImage,req,x,y)) else{
        try fail("NO_INPUT_RETRY:stale: Control fingerprint changed and no stable text anchor matched. No input sent.")
    }
    if gesture=="drag" {
        guard let endPatch=req["end_patch"] as? String,patchMatches(freshImage,endX,endY,endPatch) else{try fail("NO_INPUT_RETRY:stale: Drag destination changed. No input sent.")}
    }
    // Keyboard events must be bound to the exact focused window within the
    // target process. Never change system focus, even for a keyboard action.
    if gesture=="key" || gesture=="type" {
        guard !foreground, AXIsProcessTrusted() else {try fail("NO_INPUT_RETRY:geometry: Background keyboard requires Accessibility and an exact focused target window. No input sent.")}
        let ax=AXUIElementCreateApplication(w.pid)
        func focusMatches()->Bool {
            guard inputSafe(),let current=exactWindow(w.pid,w.id),geometry(current)==geometry(w),
                  let value=attr(ax,"AXFocusedWindow"),CFGetTypeID(value)==AXUIElementGetTypeID() else{return false}
            let focused=value as! AXUIElement
            let candidates=elements(ax,"AXWindows").filter{matchesAX($0,w)}
            return candidates.count==1 && CFEqual(focused,candidates[0])
        }
        guard focusMatches() else {try fail("NO_INPUT_RETRY:geometry: The approved window is not the target process's exact focused window. No keyboard input sent.")}
        guard let source=CGEventSource(stateID:.privateState) else{try fail("Cannot create private event source.")}
        var pairs:[(CGEvent,CGEvent)]=[]
        if gesture=="type" {
            guard let text=req["text"] as? String, !text.isEmpty,text.utf16.count<=2000,
                  let value=attr(ax,"AXFocusedUIElement"),CFGetTypeID(value)==AXUIElementGetTypeID() else{try fail("No verified focused text control. No input sent.")}
            let focused=value as! AXUIElement
            guard ["AXTextField","AXTextArea"].contains(string(focused,"AXRole")),
                  let win=attr(focused,"AXWindow"),CFGetTypeID(win)==AXUIElementGetTypeID(),
                  matchesAX(win as! AXUIElement,w) else{try fail("The exact window has no verified nonsecure text field. No input sent.")}
            for char in text {
                let units=Array(String(char).utf16)
                guard let down=CGEvent(keyboardEventSource:source,virtualKey:0,keyDown:true),
                      let up=CGEvent(keyboardEventSource:source,virtualKey:0,keyDown:false) else{try fail("Cannot construct keyboard event.")}
                units.withUnsafeBufferPointer { buf in
                    down.keyboardSetUnicodeString(stringLength:buf.count,unicodeString:buf.baseAddress)
                    up.keyboardSetUnicodeString(stringLength:buf.count,unicodeString:buf.baseAddress)
                }
                pairs.append((down,up))
            }
        } else {
            let keys:[String:CGKeyCode]=["a":0,"s":1,"d":2,"f":3,"h":4,"g":5,"z":6,"x":7,"c":8,"v":9,"b":11,"q":12,"w":13,"e":14,"r":15,"y":16,"t":17,"1":18,"2":19,"3":20,"4":21,"6":22,"5":23,"9":25,"7":26,"8":28,"0":29,"o":31,"u":32,"i":34,"p":35,"return":36,"l":37,"j":38,"k":40,"n":45,"m":46,"tab":48,"space":49,"backspace":51,"escape":53,"left":123,"right":124,"down":125,"up":126,"home":115,"end":119,"pageup":116,"pagedown":121]
            guard let key=req["key"] as? String,let code=keys[key],
                  let down=CGEvent(keyboardEventSource:source,virtualKey:code,keyDown:true),
                  let up=CGEvent(keyboardEventSource:source,virtualKey:code,keyDown:false) else{try fail("Unsupported scoped key. No input sent.")}
            pairs.append((down,up))
        }
        guard focusMatches() else {try fail("NO_INPUT_RETRY:geometry: Keyboard focus changed. No input sent.")}
        for (down,up) in pairs {
            guard focusMatches() else{try fail("Keyboard sequence interrupted; inspect the target before retrying.")}
            stampWindow(down,w,point);down.postToPid(w.pid)
            stampWindow(up,w,point);up.postToPid(w.pid)
        }
        return ["submitted":true,"verified":false,"transport":"pid-keyboard","detail":"Scoped keyboard input submitted; verify the observed result."]
    }
    let points=(0...24).map{i in screenPoint(x+(endX-x)*Double(i)/24,y+(endY-y)*Double(i)/24)}
    // Verify occlusion, including nonzero-layer overlays and menus.
    let zOrder=graphicalWindows(foreground ? nil : w.pid,hitTest:true)
    let targets=gesture=="drag" ? points : [point]
    guard inputSafe(),let current=exactWindow(w.pid,w.id),geometry(current)==geometry(w) else{
        try fail("NO_INPUT_RETRY:geometry: Target changed before input. No input sent.")
    }
    var usePIDFallback=false
    for p in targets {
        guard let top=zOrder.first(where:{$0.bounds.contains(p)}) else {
            try fail("NO_INPUT_RETRY:occluded: Target has no onscreen surface at the approved point; semantic access may still work. No input sent.")
        }
        if top.id != w.id || top.pid != w.pid {
            // A real normal-level covering window must never be clicked through.
            // If AX independently confirms the exact target behind a nonzero
            // overlay, use PID delivery only, never global HID delivery.
            if foreground && gesture != "drag" && top.layer != 0 && accessibilityHitsWindow(p,w) {
                usePIDFallback=true
            } else {
                let owner=top.ownerName.prefix(60)
                try fail("NO_INPUT_RETRY:occluded: target=\(w.id), covering=\(owner) pid=\(top.pid) window=\(top.id) layer=\(top.layer), point=\(Int(p.x)),\(Int(p.y)), mode=\(foreground ? "foreground" : "process"). No input sent.")
            }
        }
    }
    guard let source=CGEventSource(stateID:.privateState) else{try fail("Cannot create private event source.")}
    let backgroundTransport = !foreground || usePIDFallback
    var eventNumber=Int(ProcessInfo.processInfo.systemUptime*1000) & 0x3fffffff
    func dispatch(_ event:CGEvent) {
        if !backgroundTransport { event.post(tap:.cghidEventTap) }
        else {
            stampWindow(event,w,event.location)
            event.postToPid(w.pid)
        }
    }
    func send(_ type:CGEventType,_ p:CGPoint,_ count:Int64=1) throws {
        var event:CGEvent?
        if backgroundTransport {
            let nsType:NSEvent.EventType
            switch type {
                case .leftMouseDown: nsType = .leftMouseDown
                case .leftMouseUp: nsType = .leftMouseUp
                case .leftMouseDragged: nsType = .leftMouseDragged
                case .mouseMoved: nsType = .mouseMoved
                default: try fail("Unsupported pointer event.")
            }
            eventNumber += 1
            // AppKit embeds the exact window number in the event record. The
            // Quartz and window-local coordinates are stamped before posting.
            event=NSEvent.mouseEvent(with:nsType,location:CGPoint(x:p.x-w.bounds.minX,y:w.bounds.maxY-p.y),
                modifierFlags:[],timestamp:ProcessInfo.processInfo.systemUptime,
                windowNumber:Int(w.id),context:nil,eventNumber:eventNumber,clickCount:Int(count),
                pressure:type == .leftMouseDown || type == .leftMouseDragged ? 1 : 0)?.cgEvent
            event?.location=p
        } else {
            event=CGEvent(mouseEventSource:source,mouseType:type,mouseCursorPosition:p,mouseButton:.left)
        }
        guard let event=event else{try fail("Cannot construct window-scoped mouse event; no global fallback.")}
        event.setIntegerValueField(.mouseEventClickState,value:count)
        dispatch(event)
    }
    if backgroundTransport {
        // A motion event in the same approved window, not a decoy click.
        try send(.mouseMoved,point,0)
        try await Task.sleep(nanoseconds:35_000_000)
        guard inputSafe() else {try fail("Pointer preparation interrupted; inspect the target.")}
    }
    if gesture=="scroll" {
        let delta=req["delta"] as? Int ?? 0
        guard delta != 0,abs(delta)<=12,
              let event=CGEvent(scrollWheelEvent2Source:source,units:.line,wheelCount:1,wheel1:Int32(delta),wheel2:0,wheel3:0) else{try fail("Invalid scroll amount.")}
        event.location=point;dispatch(event)
    } else if gesture=="drag" {
        try send(.leftMouseDown,point)
        var last=point
        defer {try? send(.leftMouseUp,last)}
        try await Task.sleep(nanoseconds:100_000_000)
        for p in points.dropFirst() {
            guard inputSafe() else{try fail("Drag interrupted; review application state.")}
            try send(.leftMouseDragged,p);last=p
            try await Task.sleep(nanoseconds:28_000_000)
        }
    } else {
        try send(.leftMouseDown,point)
        do {try await Task.sleep(nanoseconds:45_000_000)} catch {try? send(.leftMouseUp,point);throw error}
        try send(.leftMouseUp,point)
        if gesture=="double_click" {
            guard inputSafe() else{try fail("First click sent; second click cancelled.")}
            try await Task.sleep(nanoseconds:70_000_000)
            guard inputSafe() else{try fail("First click sent; second click cancelled.")}
            try send(.leftMouseDown,point,2)
            do {try await Task.sleep(nanoseconds:45_000_000)} catch {try? send(.leftMouseUp,point,2);throw error}
            try send(.leftMouseUp,point,2)
        }
    }
    return ["submitted":true,"verified":false,"transport":backgroundTransport ? "window-routed-pid" : "foreground-hid","window_local_stamp":windowLocationSPI != nil,"detail":"Graphical \(gesture) submitted; delivery is not verified until the authorized window changes as expected."]
}
func installedApps()->[[String:Any]] {
    let dirs=["/Applications","/System/Applications","/System/Applications/Utilities",NSHomeDirectory()+"/Applications"]
    var result:[[String:Any]]=[],seen=Set<String>()
    // Include apps installed inside vendor folders (e.g. Native Instruments),
    // but do not descend into app bundles, hidden directories, or symlinks.
    func scan(_ root:URL,_ depth:Int) {
        let urls=(try? FileManager.default.contentsOfDirectory(at:root,includingPropertiesForKeys:[.isDirectoryKey,.isSymbolicLinkKey],options:[.skipsHiddenFiles])) ?? []
        for url in urls.sorted(by:{$0.path<$1.path}) {
            if url.pathExtension.lowercased()=="app" {
                guard let bundle=Bundle(url:url),let id=bundle.bundleIdentifier,!seen.contains(id),
                      !["com.fennokw.poda","com.fennokw.poda.native"].contains(id),
                      bundle.executableURL != nil else {continue}
                seen.insert(id)
                let names=[bundle.object(forInfoDictionaryKey:"CFBundleDisplayName") as? String,
                           bundle.object(forInfoDictionaryKey:"CFBundleName") as? String,
                           url.deletingPathExtension().lastPathComponent].compactMap{$0}.filter{!$0.isEmpty}
                result.append(["bundle":id,"name":names.first ?? id,"aliases":names,"path":url.path])
            } else if depth>0,let values=try? url.resourceValues(forKeys:[.isDirectoryKey,.isSymbolicLinkKey]),values.isDirectory==true,values.isSymbolicLink != true {
                scan(url,depth-1)
            }
        }
    }
    for path in dirs {scan(URL(fileURLWithPath:path),2)}
    return result
}
// Probe the actual worker, not the Electron host or a cached Settings row.
func permissionStatus() -> [String:Any] {
    ["trusted":AXIsProcessTrusted(),"screen_recording":CGPreflightScreenCaptureAccess(),
     "post_events":CGPreflightPostEventAccess(),"helper_path":CommandLine.arguments[0],"helper_bundle":Bundle.main.bundleIdentifier ?? "unbundled","helper_app":Bundle.main.bundleURL.path]
}
func accessibilityDenied() throws -> Never {
    try fail("Native worker lacks Accessibility. Remove and re-add the current PODA.app in Privacy & Security > Accessibility, then quit and reopen PODA. If macOS names another helper, authorize that identity.")
}
@MainActor func run(_ req: [String:Any]) async throws -> [String:Any] {
    let op = req["op"] as? String ?? ""
    if op == "status" {
        var status=permissionStatus()
        status["version"]=1; status["transport"]="stdio"; status["network"]=false
        return status
    }
    if op == "request_permissions" {
        if !AXIsProcessTrusted() {
            _=AXIsProcessTrustedWithOptions([kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String:true] as CFDictionary)
        }
        if !CGPreflightPostEventAccess() { _=CGRequestPostEventAccess() }
        if !CGPreflightScreenCaptureAccess() { _=CGRequestScreenCaptureAccess() }
        return permissionStatus()
    }
    if op == "installed" { return ["apps":installedApps()] }
    if op == "find_window" {
        guard let label=req["label"] as? String,label.count<=120 else {try fail("Specify the requested application name.")}
        func normalize(_ value:String)->String {
            String(value.lowercased().filter{$0.isLetter || $0.isNumber})
        }
        let needle=normalize(label)
        guard needle.count>=3 else {try fail("Application name is too short.")}
        var matches:[[String:Any]]=[]
        // Metadata only: only return titles matching the user's requested app.
        // Dev Electron applications may advertise "Electron" as process name.
        let all=graphicalWindows(nil,hitTest:true,includeOffscreen:true).filter{$0.bounds.width>=100 && $0.bounds.height>=70}
        let projectRoot=(req["project_root"] as? String).map{URL(fileURLWithPath:$0).resolvingSymlinksInPath().path}
        var titles:[CGWindowID:String]=[:]
        if CGPreflightScreenCaptureAccess(), #available(macOS 14.0, *) {
            if let content=try? await SCShareableContent.excludingDesktopWindows(true,onScreenWindowsOnly:false) {
                for window in content.windows {
                    if let title=window.title, !title.isEmpty { titles[window.windowID]=title }
                }
            }
        }
        // Use title metadata from WindowServer, ScreenCaptureKit and AX.
        // Never capture or inspect content until the exact window is approved.
        for w in all {
            guard let app=NSRunningApplication(processIdentifier:w.pid),
                  !app.isTerminated,let id=app.bundleIdentifier,
                  !["com.fennokw.poda","com.fennokw.poda.native"].contains(id) else {continue}
            let insideProject=projectRoot.map{root in
                app.bundleURL?.resolvingSymlinksInPath().path.hasPrefix(root+"/") == true
            } ?? false
            var names=[w.title,titles[w.id] ?? ""]
            if AXIsProcessTrusted() && (insideProject || id=="com.github.Electron" || app.localizedName=="Electron" || normalize(app.localizedName ?? "").hasPrefix(needle)) && !names.contains(where:{normalize($0).hasPrefix(needle)}) {
                let ax=AXUIElementCreateApplication(w.pid)
                AXUIElementSetMessagingTimeout(ax,0.4)
                let axWindows=elements(ax,"AXWindows").filter{matchesAX($0,w)}
                if axWindows.count==1 {names.append(string(axWindows[0],"AXTitle"))}
            }
            let matchedTitle=names.first(where:{!$0.isEmpty && normalize($0).hasPrefix(needle)})
            guard matchedTitle != nil || insideProject else{continue}
            let title=matchedTitle ?? label+" — project-local window "+String(w.id)
            // Same eligibility as the actual connect path.
            guard graphicalWindows(w.pid,includeOffscreen:true).contains(where:{$0.id==w.id}) else{continue}
            matches.append(["bundle":id,"name":app.localizedName ?? id,"pid":Int(w.pid),
                            "matched_window":["id":"cg:"+String(w.id),"title":title,"source":"window-server",
                                              "width":Int(w.bounds.width),"height":Int(w.bounds.height)]])
        }
        return ["apps":matches]
    }
    if op == "launch" {
        guard let bundle=req["bundle"] as? String,
              !["com.fennokw.poda","com.fennokw.poda.native"].contains(bundle) else {try fail("Invalid application identity.")}
        let path=(req["path"] as? String) ?? (installedApps().first(where:{$0["bundle"] as? String==bundle})?["path"] as? String)
        guard let path=path else {try fail("Installed application no longer matches.")}
        let url=URL(fileURLWithPath:path).resolvingSymlinksInPath()
        guard url.pathExtension.lowercased()=="app",let local=Bundle(url:url),
              local.bundleIdentifier==bundle,let executable=local.executableURL,
              FileManager.default.isExecutableFile(atPath:executable.path) else {try fail("Installed application identity or executable changed.")}
        let config=NSWorkspace.OpenConfiguration()
        config.activates=false
        let app=try await NSWorkspace.shared.openApplication(at:url,configuration:config)
        guard app.bundleIdentifier==bundle else {try fail("Launched application identity could not be verified.")}
        return ["bundle":bundle,"pid":Int(app.processIdentifier),"submitted":true,"verified":true,"detail":"Application process is running; discover its windows next."]
    }
    if op == "apps" {
        let windowOwners=Set(graphicalWindows(nil,includeOffscreen:true).map{$0.pid})
        return ["apps":NSWorkspace.shared.runningApplications.filter { $0.activationPolicy == .regular || windowOwners.contains($0.processIdentifier) }.compactMap { a -> [String:Any]? in
            guard let id = a.bundleIdentifier, let name = a.localizedName else { return nil }
            let aliases=[name,a.bundleURL?.deletingPathExtension().lastPathComponent].compactMap{$0}
            return ["bundle":id,"name":name,"aliases":aliases,"pid":Int(a.processIdentifier)]
        }]
    }
    guard let bundle = req["bundle"] as? String, let pid = req["pid"] as? Int,
          let app = NSRunningApplication(processIdentifier:pid_t(pid)), app.bundleIdentifier == bundle,
          !app.isTerminated else { try fail("Application identity changed; select it again.") }
    let axTrusted=AXIsProcessTrusted()
    // Do not query the AX API at all if this worker is not trusted.
    let windows: [AXUIElement]
    if axTrusted {
        let ax=AXUIElementCreateApplication(pid_t(pid))
        AXUIElementSetMessagingTimeout(ax,1.5)
        // Electron may withhold its Chromium AX tree until assistive access
        // is enabled. Only request this after explicit window approval.
        if op == "observe" && req["request_permissions"] as? Bool == true &&
            (bundle=="com.github.Electron" || app.localizedName=="Electron" ||
             app.bundleURL.map{FileManager.default.fileExists(atPath:$0.appendingPathComponent("Contents/Frameworks/Electron Framework.framework").path)}==true) {
            _=AXUIElementSetAttributeValue(ax,"AXManualAccessibility" as CFString,true as CFTypeRef)
        }
        windows=elements(ax,"AXWindows")
    } else { windows=[] }
    let titles = windows.map { string($0,"AXTitle") }
    let graphics = graphicalWindows(pid_t(pid),includeOffscreen:true)
    let onscreenIDs=Set(graphicalWindows(pid_t(pid),hitTest:true).map{$0.id})
    var choices: [[String:Any]] = graphics.map { w in
        ["id":"cg:"+String(w.id), "title":w.title.isEmpty ? "\(app.localizedName ?? bundle) — Window \(w.id)" : w.title,
         "source":"window-server", "width":Int(w.bounds.width),"height":Int(w.bounds.height),
         "onscreen":onscreenIDs.contains(w.id),"layer":w.layer]
    }
    for (i,w) in windows.enumerated() {
        let title=titles[i]
        if !graphics.contains(where:{ matchesAX(w,$0) }) {
            choices.append(["id":"ax:"+String(i)+":"+axIdentity(w),"title":title.isEmpty ? "\(app.localizedName ?? bundle) — Accessibility window \(i+1)" : title,"source":"accessibility"])
        }
    }
    if op == "windows" { return ["windows":choices,"screen_recording":CGPreflightScreenCaptureAccess()] }
    guard let selectedID = req["window"] as? String else { try fail("Select an open window.") }
    if op == "action" && !axTrusted { try accessibilityDenied() }
    if !selectedID.hasPrefix("cg:") && !axTrusted {
        if op == "observe" && req["request_permissions"] as? Bool == true {
            _ = AXIsProcessTrustedWithOptions([kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String:true] as CFDictionary)
        }
        try accessibilityDenied()
    }
    var selectedAX: AXUIElement?
    var selectedCG: GraphicalWindow?
    if selectedID.hasPrefix("cg:") {
        guard let number=UInt32(selectedID.dropFirst(3)) else { try fail("Invalid graphical window identity.") }
        guard let w=exactWindow(pid_t(pid),number) else {
            try fail("Selected graphical window identity no longer exists for the approved process. No input sent; rediscover the window.")
        }
        selectedCG=w
        let matches=windows.filter{matchesAX($0,w)}
        if matches.count==1 { selectedAX=matches.first }
    } else if selectedID.hasPrefix("ax:") {
        let p=selectedID.split(separator:":",maxSplits:2)
        guard p.count==3,let i=Int(p[1]),windows.indices.contains(i),axIdentity(windows[i])==String(p[2]) else { try fail("Accessibility window changed.") }
        selectedAX=windows[i]
    } else {
        let matches=windows.filter{string($0,"AXTitle")==selectedID}
        guard matches.count==1 else { try fail("Select a stable window identifier.") }
        selectedAX=matches[0]
    }
    // Permission requests happen only on a user-approved session connection.
    // A graphical read does not require AX, but capture and input retain their
    // own independent system permission checks.
    if op == "observe" && req["request_permissions"] as? Bool == true {
        let mode=req["mode"] as? String ?? "observe"
        if mode == "edit" && !axTrusted {
            _ = AXIsProcessTrustedWithOptions([kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String:true] as CFDictionary)
            try accessibilityDenied()
        }
        if selectedCG != nil && (mode == "graphical" || (mode == "observe" && !axTrusted)) {
            if !CGPreflightScreenCaptureAccess() {
                _ = CGRequestScreenCaptureAccess()
            }
            if mode == "graphical" && !CGPreflightPostEventAccess() {
                if !AXIsProcessTrusted() { _ = AXIsProcessTrustedWithOptions([kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String:true] as CFDictionary) }
                _ = CGRequestPostEventAccess()
            }
        }
    }
    let title=selectedCG?.title ?? selectedAX.map{string($0,"AXTitle")} ?? ""
    if op == "capture" {
        guard let w=selectedCG else { try fail("Select a WindowServer window to capture it.") }
        // ScreenCaptureKit captures the selected window, not the active display.
        // Observation must never activate or raise any application.
        for attempt in 0..<3 {
            guard let fresh=exactWindow(w.pid,w.id) else {
                try fail("Selected graphical window identity no longer exists for the approved process. No input sent; rediscover the window.")
            }
            do {
                let shot=try await capture(fresh)
                if let current=exactWindow(w.pid,w.id), geometry(current)==geometry(fresh) { return shot }
                if attempt==2 {try fail("Window geometry changed during capture. No input sent.")}
            } catch {
                if attempt==2 || !CGPreflightScreenCaptureAccess() {throw error}
            }
            try await Task.sleep(nanoseconds:200_000_000)
        }
        try fail("Window capture remained unstable. No input sent.")
    }
    if op == "point" {
        guard CGPreflightPostEventAccess() else {
            try fail("Native worker lacks permission to post input events. In Privacy & Security > Accessibility remove and re-add the current PODA.app (or helper named by macOS), quit and reopen PODA, then approve a fresh action.")
        }
        guard let w=selectedCG else { try fail("Select a graphical window first.") }
        return try await pointer(req,w,app)
    }
    let nodes = selectedAX.map{collect($0)} ?? []
    let data = nodes.map { $0.data }
    let stamp = try digest(["pid":pid,"bundle":bundle,"window":selectedID,"nodes":data])
    let snapshot: [String:Any] = ["bundle":bundle,"pid":pid,"window":selectedID,"title":title,"snapshot":stamp,"elements":data,"graphical":selectedCG != nil,
        "frontmost":NSWorkspace.shared.frontmostApplication?.processIdentifier == pid_t(pid),"permissions":permissionStatus()]
    if op == "observe" { return snapshot }
    guard op == "action",
          let target = req["element"] as? String,
          let node = nodes.first(where:{$0.data["id"] as? String == target}),
          node.data["enabled"] as? Bool == true else { try fail("Interface changed or element unavailable. Observe again.") }
    // Dynamic Electron trees often change unrelated timers/labels between
    // observation and action. A press may proceed only if the exact node is
    // unchanged and its semantic label is unique in the current window.
    if req["snapshot"] as? String != stamp {
        guard req["action"] as? String == "press",
              let expected=req["expected_node"] as? [String:Any],
              try digest(expected)==digest(node.data) else {
            try fail("NO_AX_INPUT_RETRY: Interface changed or element unavailable. Observe again.")
        }
        let title=node.data["title"] as? String ?? ""
        let desc=node.data["description"] as? String ?? ""
        let role=node.data["role"] as? String ?? ""
        guard !title.isEmpty || !desc.isEmpty else {
            try fail("NO_AX_INPUT_RETRY: Unlabeled control changed. Observe again.")
        }
        let matches=nodes.filter { ($0.data["title"] as? String ?? "")==title &&
            ($0.data["description"] as? String ?? "")==desc &&
            ($0.data["role"] as? String ?? "")==role }
        guard matches.count==1 else {try fail("NO_AX_INPUT_RETRY: Control label is ambiguous. Observe again.")}
    }
    // Public AX actions are non-focus-stealing, but if the human owns this app
    // in the foreground, wait. No synthetic global input, clipboard, or scripts.
    let foregroundApproved=req["foreground"] as? Bool == true
    guard NSWorkspace.shared.frontmostApplication?.processIdentifier != pid_t(pid) ||
          (foregroundApproved && !CGEventSource.buttonState(.hidSystemState,button:.left) && !CGEventSource.buttonState(.hidSystemState,button:.right)) else {
        try fail("The selected application is in use or foreground control is not approved.")
    }
    let action = req["action"] as? String ?? ""
    let role = node.data["role"] as? String ?? ""
    if action == "set_text" {
        guard ["AXTextArea","AXTextField"].contains(role), node.data["writable"] as? Bool == true,
            let text = req["text"] as? String, text.utf8.count <= 16000 else { try fail("Unsupported text edit.") }
        guard AXUIElementSetAttributeValue(node.element,"AXValue" as CFString,text as CFString) == .success else { try fail("Text edit rejected by app.") }
        let actual = attr(node.element,"AXValue") as? String
        return ["submitted":true,"verified":actual == text,"detail":actual == text ? "Exact field value verified." : "Field value not verified; do not retry automatically."]
    }
    if action == "press" {
        guard ["AXButton","AXCheckBox","AXRadioButton","AXPopUpButton","AXMenuButton"].contains(role),
            (node.data["actions"] as? [String] ?? []).contains("AXPress") else { try fail("Element does not support AXPress.") }
        guard AXUIElementPerformAction(node.element,"AXPress" as CFString) == .success else { try fail("Press rejected by app.") }
        return ["submitted":true,"verified":false,"detail":"Press submitted; inspect resulting application state before another action."]
    }
    try fail("Unsupported action.")
}
@main struct PODANative {
    @MainActor static func main() async {
        do {
            let bytes = FileHandle.standardInput.readDataToEndOfFile()
            guard bytes.count <= 65536, let request = try JSONSerialization.jsonObject(with:bytes) as? [String:Any] else { try fail("Invalid request.") }
            output(["ok":true,"result":try await run(request)])
        } catch let e as DriverError { output(["ok":false,"error":e.message]); exit(1) }
        catch { output(["ok":false,"error":"Native helper could not process the request."]); exit(1) }
    }
}
