// PODA Native: original implementation using public Apple APIs.
// Design references: Cua Driver's isolated worker and OpenComputer's semantic,
// non-focus-stealing actions. No third-party runtime, HTTP, or telemetry.
import Foundation
import AppKit
import ApplicationServices
import CryptoKit
import ScreenCaptureKit
import Vision
import CoreGraphics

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
@MainActor func run(_ req: [String:Any]) async throws -> [String:Any] {
    let op = req["op"] as? String ?? ""
    if op == "status" { return ["trusted":AXIsProcessTrusted(),"version":1,"transport":"stdio","network":false] }
    if op == "apps" {
        return ["apps":NSWorkspace.shared.runningApplications.filter { $0.activationPolicy == .regular }.compactMap { a -> [String:Any]? in
            guard let id = a.bundleIdentifier, let name = a.localizedName else { return nil }
            return ["bundle":id,"name":name,"pid":Int(a.processIdentifier)]
        }]
    }
    guard AXIsProcessTrusted() else { try fail("Grant Accessibility permission to PODA in System Settings.") }
    guard let bundle = req["bundle"] as? String, let pid = req["pid"] as? Int,
          let app = NSRunningApplication(processIdentifier:pid_t(pid)), app.bundleIdentifier == bundle,
          !app.isTerminated else { try fail("Application identity changed; select it again.") }
    let ax = AXUIElementCreateApplication(pid_t(pid))
    AXUIElementSetMessagingTimeout(ax,1.5)
    let windows = elements(ax,"AXWindows")
    let titles = windows.map { string($0,"AXTitle") }
    if op == "windows" { return ["windows":titles.enumerated().map { ["index":$0.offset,"title":$0.element] }] }
    guard let title = req["window"] as? String, !title.isEmpty,
          titles.filter({$0 == title}).count == 1,
          let i = titles.firstIndex(of:title) else { try fail("Select a uniquely named open window.") }
    if op == "capture" {
        guard #available(macOS 14.0, *) else { try fail("Window previews require macOS 14 or later.") }
        guard CGPreflightScreenCaptureAccess() else { try fail("Allow Screen Recording for PODA in System Settings before capturing a window.") }
        let content = try await SCShareableContent.excludingDesktopWindows(true,onScreenWindowsOnly:false)
        let matching = content.windows.filter { $0.owningApplication?.processID == pid_t(pid) && $0.title == title }
        guard matching.count == 1, let selected = matching.first else { try fail("The selected window is not uniquely available for capture.") }
        let filter = SCContentFilter(desktopIndependentWindow:selected)
        let conf = SCStreamConfiguration()
        let scale = min(1.0, 1200.0 / max(max(selected.frame.width,selected.frame.height),1))
        conf.width = max(1,Int(selected.frame.width*scale))
        conf.height = max(1,Int(selected.frame.height*scale))
        conf.showsCursor = false
        let image = try await SCScreenshotManager.captureImage(contentFilter:filter,configuration:conf)
        guard let png = NSBitmapImageRep(cgImage:image).representation(using:.png,properties:[:]),
              png.count <= 2_500_000 else { try fail("Window image exceeds the preview size limit.") }
        let recognition = VNRecognizeTextRequest()
        recognition.recognitionLevel = .fast
        try? VNImageRequestHandler(cgImage:image,options:[:]).perform([recognition])
        let lines = (recognition.results ?? []).prefix(60).compactMap { $0.topCandidates(1).first?.string }
        return ["image":png.base64EncodedString(),"ocr":lines.joined(separator:"\n").prefix(4000).description,
                "width":image.width,"height":image.height,"window":title]
    }
    let nodes = collect(windows[i])
    let data = nodes.map { $0.data }
    let stamp = try digest(["pid":pid,"bundle":bundle,"window":title,"nodes":data])
    let snapshot: [String:Any] = ["bundle":bundle,"pid":pid,"window":title,"snapshot":stamp,"elements":data,
        "frontmost":NSWorkspace.shared.frontmostApplication?.processIdentifier == pid_t(pid)]
    if op == "observe" { return snapshot }
    guard op == "action", req["snapshot"] as? String == stamp,
          let target = req["element"] as? String,
          let node = nodes.first(where:{$0.data["id"] as? String == target}),
          node.data["enabled"] as? Bool == true else { try fail("Interface changed or element unavailable. Observe again.") }
    // Public AX actions are non-focus-stealing, but if the human owns this app
    // in the foreground, wait. No synthetic global input, clipboard, or scripts.
    guard NSWorkspace.shared.frontmostApplication?.processIdentifier != pid_t(pid) else {
        try fail("The selected application is in the foreground. Switch back to PODA before approving.")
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
