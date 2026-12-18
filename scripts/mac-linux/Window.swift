import AppKit
import MetalKit
import CoreImage
import WebKit
import Foundation
import Darwin
signal(SIGPIPE,SIG_IGN)
#if APKSIM_DESKTOP
let playerName = URL(fileURLWithPath: CommandLine.arguments[2]).deletingPathExtension().lastPathComponent
#else
let playerName = "APKSim ARM64"
#endif
let proc=Process(), input=Pipe(), output=Pipe()
func command(_ s:String){
    try? input.fileHandleForWriting.write(contentsOf:Data((s+"\n").utf8))
}
// Keep input on Display and WebKit overlays above this non-interactive surface.
final class MetalSurface: MTKView {
    private let queue: MTLCommandQueue
    private let context: CIContext
    private let rgb = CGColorSpace(name: CGColorSpace.sRGB)!
    private var frameImage: CIImage?
    private var firstFrame = true
    var failed: (() -> Void)?

    init?(bounds: CGRect) {
        guard let gpu = MTLCreateSystemDefaultDevice(), let queue = gpu.makeCommandQueue() else { return nil }
        self.queue = queue
        context = CIContext(mtlCommandQueue: queue, options: [.cacheIntermediates: false])
        super.init(frame: bounds, device: gpu)
        framebufferOnly = false
        colorspace = rgb
        isPaused = true
        enableSetNeedsDisplay = true
        autoresizingMask = [.width, .height]
    }

    required init(coder: NSCoder) { fatalError("Programmatic view") }
    override func hitTest(_ point: NSPoint) -> NSView? { nil }

    func present(_ image: CIImage) {
        frameImage = image
        needsDisplay = true
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let image = frameImage, let drawable = currentDrawable else { return }
        guard let buffer = queue.makeCommandBuffer() else { failed?(); return }
        let texture = drawable.texture
        let bounds = CGRect(x: 0, y: 0, width: texture.width, height: texture.height)
        let scaled = image.transformed(by: CGAffineTransform(scaleX: bounds.width / image.extent.width,
                                                            y: bounds.height / image.extent.height))
        let destination = CIRenderDestination(mtlTexture: texture, commandBuffer: buffer)
        destination.colorSpace = rgb
        destination.isFlipped = true
        do {
            try context.startTask(toRender: scaled, to: destination)
        } catch {
            failed?()
            return
        }
        let report = firstFrame
        firstFrame = false
        buffer.addCompletedHandler { [weak self] command in
            if command.status == .completed {
                if report { fputs("APKSim display: Metal completed on \(command.device.name)\n", stderr) }
            } else {
                DispatchQueue.main.async { self?.failed?() }
            }
        }
        buffer.present(drawable)
        buffer.commit()
    }
}

class Display:NSImageView {
    private var surface: MetalSurface?
    private var latest: Data?
    func configureDisplay() {
        if ProcessInfo.processInfo.environment["APKSIM_GPU"] != "0",
           let metal = MetalSurface(bounds: bounds) {
            surface = metal
            metal.failed = { [weak self] in self?.useAppKit() }
            addSubview(metal)
        } else {
            useAppKit()
        }
    }
    private func useAppKit() {
        surface?.removeFromSuperview()
        surface = nil
        if let latest {
            image = NSImage(data: latest)
            window?.title = playerName
        }
        fputs("APKSim display: AppKit fallback\n", stderr)
    }
    func receive(_ jpeg: Data, width: Int, height: Int) {
        guard width > 0, height > 0 else { return }
        let first = latest == nil
        if let surface {
            guard let frame = CIImage(data: jpeg), !frame.extent.isEmpty else { return }
            surface.present(frame)
        } else {
            guard let frame = NSImage(data: jpeg) else { return }
            image = frame
        }
        latest = jpeg
        px = CGFloat(width)
        py = CGFloat(height)
        if first { fputs("APKSim window: frame received \(width)x\(height)\n", stderr) }
        window?.title = playerName + (surface == nil ? "" : " · Metal")
    }
    var start:NSPoint?
    var startTime=0.0
    var px:CGFloat=768,py:CGFloat=1664
    override var acceptsFirstResponder:Bool{true}
    override var isFlipped:Bool{true}
    func location(_ e:NSEvent)->NSPoint{
        let p=convert(e.locationInWindow,from:nil)
        return NSPoint(x:max(0,min(px-1,floor(px*p.x/bounds.width))),y:max(0,min(py-1,floor(py*p.y/bounds.height))))
    }
    override func mouseDown(with e:NSEvent){
        window?.makeFirstResponder(self)
        start=location(e);startTime=e.timestamp
    }
    override func mouseUp(with e:NSEvent){
        guard let a=start else{return};start=nil
        let b=location(e)
        if hypot(a.x-b.x,a.y-b.y)<12 {command("tap \(Int(b.x)) \(Int(b.y))")}
        else {command("swipe \(Int(a.x)) \(Int(a.y)) \(Int(b.x)) \(Int(b.y)) \(min(1500,max(90,Int((e.timestamp-startTime)*1000))))")}
    }
    override func scrollWheel(with e:NSEvent){
        let a=location(e)
        if e.scrollingDeltaY != 0 {command("wheel \(Int(a.x)) \(Int(a.y)) \(e.scrollingDeltaY > 0 ? 1 : -1)")}
    }
    override func keyDown(with e:NSEvent){
        switch e.keyCode {
        case 53: command("back")
        case 51: command("key DEL")
        case 36: command("key ENTER")
        default:
            if e.modifierFlags.contains(.command) {if e.charactersIgnoringModifiers=="q" {window?.close()};return}
            if let c=e.characters,!c.isEmpty,c.unicodeScalars.allSatisfy({!CharacterSet.controlCharacters.contains($0)}) {command("type "+c)}
        }
    }
}
// Only the online launcher may render remote pages. The local test mode
// blocks network resources as well as non-blank top-level navigations.
let onlineWeb=CommandLine.arguments.contains("APKSIM_MAC_WEB=1") && CommandLine.arguments.contains("bridge")
let webTest = !onlineWeb && ProcessInfo.processInfo.environment["APKSIM_LOCAL_WEB_TEST"]=="1"
// Use the same origins for navigation and WebKit subresources. An invalid
// non-empty list must never silently switch the window to unrestricted HTTPS.
func httpsPatterns(online: Bool, domains: String?) -> [String] {
    guard online else { return [] }
    let list = (domains ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
    if list.isEmpty { return ["^https://[a-z0-9.-]+(:443)?/"] }
    var patterns = [String]()
    for entry in list.lowercased().components(separatedBy: ",") {
        let domain = entry.trimmingCharacters(in: .whitespacesAndNewlines)
        guard domain.range(of: "^[a-z0-9-]+([.][a-z0-9-]+)+$", options: .regularExpression) != nil else {
            fputs("Invalid APKSIM_WEB_DOMAINS entry; HTTPS blocked for this window\n", stderr)
            return []
        }
        patterns.append("^https://([a-z0-9-]+[.])*" + domain.replacingOccurrences(of: ".", with: "[.]") + "(:443)?/")
    }
    return patterns
}
let webPatterns = httpsPatterns(online: onlineWeb, domains: ProcessInfo.processInfo.environment["APKSIM_WEB_DOMAINS"])
let webStore=WKWebsiteDataStore.nonPersistent()
var pages=[Int:Page]()
func decoded(_ s:Substring)->String {
    guard let d=Data(base64Encoded:String(s)) else{return ""}
    return String(decoding:d,as:UTF8.self)
}
func allowed(_ url:URL)->Bool {
    if url.absoluteString=="about:blank" {return true}
    guard onlineWeb, url.scheme=="https",url.user==nil,url.password==nil,
          url.port==nil || url.port==443,let host=url.host?.lowercased() else{return false}
    let origin = "https://" + host + "/"
    return webPatterns.contains { origin.range(of: $0, options: .regularExpression) != nil }
}
final class PageHandler:NSObject,WKScriptMessageHandler {
    weak var page:Page?
    func userContentController(_ controller:WKUserContentController,didReceive message:WKScriptMessage){
        page?.userContentController(controller,didReceive:message)
    }
}
final class Page:NSObject,WKNavigationDelegate {
    let tag:Int
    var browser:WKWebView?
    var backlog=[String]()
    var position:CGRect?
    var progress:NSKeyValueObservation?
    var titleObserver:NSKeyValueObservation?
    var waiting=[String]()
    var ready=false
    var scriptsEnabled=false
    init(_ tag:Int){
        self.tag=tag
        super.init()
        let block:[String:Any]=["trigger":["url-filter":".*"],"action":["type":"block"]]
        var rules=[block]
        for pattern in ["^about:blank","^data:","^blob:"] + webPatterns {
            rules.append(["trigger":["url-filter":pattern],"action":["type":"ignore-previous-rules"]])
        }
        let json=String(decoding:try! JSONSerialization.data(withJSONObject:rules),as:UTF8.self)
        WKContentRuleListStore.default().compileContentRuleList(forIdentifier:"APKSimWeb-"+String(onlineWeb),encodedContentRuleList:json){[weak self] rules,err in
            guard let self=self else{return}
            guard let rules=rules else { fputs("WebKit rules failed\n",stderr);self.event("error","rules");return }
            let config=WKWebViewConfiguration()
            config.websiteDataStore=webStore
            config.userContentController.add(rules)
            config.preferences.javaScriptCanOpenWindowsAutomatically=false
            let handler=PageHandler()
            handler.page=self
            config.userContentController.add(handler,name:"apkView")
            let b=WKWebView(frame:.zero,configuration:config)
            self.browser=b
            b.isHidden=true
            b.navigationDelegate=self
            self.progress=b.observe(\.estimatedProgress,options:.new){[weak self] w,_ in
                self?.event("progress",String(Int(w.estimatedProgress*100)))
            }
            self.titleObserver=b.observe(\.title,options:.new){[weak self] w,_ in self?.event("title",w.title ?? "")}
            view.addSubview(b)
            let q=self.backlog
            self.backlog=[]
            for s in q {self.handle(s)}
        }
    }
    func event(_ type:String,_ value:String){
        guard value.utf8.count<1048576 else{return}
        if ["start","finish","error"].contains(type){fputs("WebKit event: \(type)\n",stderr)}
        command("web \(tag) \(type) "+Data(value.utf8).base64EncodedString())
    }
    func relinquishFocus(_ b:WKWebView) {
        guard let window=b.window else{return}
        if let target=window.firstResponder as? NSView, target !== b && !target.isDescendant(of:b) && target !== view {return}
        window.makeFirstResponder(view)
        if webTest {fputs("Web focus returned: \(window.firstResponder === view)\n",stderr)}
    }
    func update(){
        guard let b=browser,let r=position else{return}
        let sx=view.bounds.width/view.px,sy=view.bounds.height/view.py
        let target=CGRect(x:r.minX*sx,y:r.minY*sy,width:r.width*sx,height:r.height*sy).intersection(view.bounds)
        if target.isEmpty {relinquishFocus(b)}
        b.isHidden=target.isEmpty
        if !target.isEmpty { b.frame=target }
    }
    var bindings="[]"
    var bundled=false
    func installBindings(_ b:WKWebView){
        let controller=b.configuration.userContentController
        controller.removeAllUserScripts()
        guard bundled,scriptsEnabled,let bytes=bindings.data(using:.utf8),
              let rows=try? JSONSerialization.jsonObject(with:bytes) as? [[Any]],
              !rows.isEmpty,let data=try? JSONSerialization.data(withJSONObject:rows) else{return}
        let source="""
        (() => {
          const objects=Object.create(null);
          for (const [name,method,id] of \(String(decoding:data,as:UTF8.self))) {
            if (typeof name!=='string'||typeof method!=='string'||!Number.isInteger(id)) continue;
            const obj=objects[name]||(objects[name]=Object.create(null));
            obj[method]=(...args)=>window.webkit.messageHandlers.apkView.postMessage([id,args]);
          }
          for (const name of Object.keys(objects)) {
            if (!(name in window)) Object.defineProperty(window,name,{value:objects[name]});
          }
        })();
        """
        controller.addUserScript(WKUserScript(source:source,injectionTime:.atDocumentStart,forMainFrameOnly:true))
    }
    func userContentController(_ controller:WKUserContentController,didReceive message:WKScriptMessage){
        guard bundled,message.frameInfo.isMainFrame, message.webView === browser,
              message.frameInfo.request.url?.absoluteString=="about:blank",
              let pair=message.body as? [Any],pair.count==2,let key=pair[0] as? Int,
              let values=pair[1] as? [String],let bytes=try? JSONSerialization.data(withJSONObject:values) else{return}
        event("invoke \(key)",String(decoding:bytes,as:UTF8.self))
    }
    func handle(_ s:String){
        guard let b=browser else{if backlog.count<128 {backlog.append(s)};return}
        let f=s.split(separator:" ",omittingEmptySubsequences:false)

        switch f.first {
        case "rect" where f.count==5:
            let a=f.dropFirst().compactMap{Double($0)}
            if a.count==4 && a.allSatisfy({$0.isFinite && abs($0)<65536}){
                position=CGRect(x:a[0],y:a[1],width:a[2],height:a[3]);update()
            }
        case "bindings" where f.count==2: bindings=decoded(f[1])
        case "hide": position=nil;relinquishFocus(b);b.isHidden=true
        case "url","html","asset":
            guard f.count>=3,let url=URL(string:decoded(f[2])),allowed(url) else {
                fputs("WebKit blocked unsupported origin\n",stderr);event("error","origin");return
            }
            ready=false
            scriptsEnabled=(f[1]=="1")
            bundled=(f[0]=="asset")
            installBindings(b)
            if f[0] != "url", f.count==4 {
                if f[0]=="asset" {fputs("WebKit event: asset\n",stderr)}
                b.loadHTMLString(decoded(f[3]),baseURL:url.scheme=="https" ? url:nil)
            } else {b.load(URLRequest(url:url))}
        case "eval" where f.count==3:
            guard scriptsEnabled else{event("result "+String(f[1]),"null");return}
            guard ready else{if waiting.count<64 {waiting.append(s)};return}
            guard let id=Int(f[1]) else{return}
            b.evaluateJavaScript(decoded(f[2])){[weak self] result,error in
                let json=result.flatMap{try? JSONSerialization.data(withJSONObject:$0,options:.fragmentsAllowed)}
                self?.event("result \(id)",json.map{String(decoding:$0,as:UTF8.self)} ?? "null")
            }
        case "reload": b.reload()
        default: break
        }
    }
    func webView(_ webView:WKWebView,decidePolicyFor action:WKNavigationAction,preferences:WKWebpagePreferences,decisionHandler:@escaping(WKNavigationActionPolicy, WKWebpagePreferences)->Void){
        guard let url=action.request.url,allowed(url) else{decisionHandler(.cancel,preferences);return}
        if action.targetFrame?.isMainFrame==true && url.scheme=="https" && bundled {
            bundled=false
            installBindings(webView)
        }
        preferences.allowsContentJavaScript=scriptsEnabled
        decisionHandler(.allow,preferences)
    }
    func webView(_ b:WKWebView,didStartProvisionalNavigation navigation:WKNavigation!){
        event("start",b.url?.absoluteString ?? "about:blank")
    }
    func webView(_ b:WKWebView,didFinish navigation:WKNavigation!){
        ready=true
        event("finish",b.url?.absoluteString ?? "about:blank")
        let q=waiting;waiting=[]
        for s in q {handle(s)}
        if webTest {
            DispatchQueue.main.asyncAfter(deadline:.now()+0.4){
            b.takeSnapshot(with:nil){image,_ in
                if let image=image,let tiff=image.tiffRepresentation,let bitmap=NSBitmapImageRep(data:tiff){
                    let color=bitmap.colorAt(x:bitmap.pixelsWide/2,y:bitmap.pixelsHigh/2)?.usingColorSpace(.sRGB)
                    if let c=color {fputs("Web probe center RGB \(Int(c.redComponent*255)) \(Int(c.greenComponent*255)) \(Int(c.blueComponent*255))\n",stderr)}
                }
            }
        }
    }
    }
    func webView(_ b:WKWebView,didFailProvisionalNavigation navigation:WKNavigation!,withError error:Error){event("error","navigation")}
    func webView(_ b:WKWebView,didFail navigation:WKNavigation!,withError error:Error){event("error","navigation")}
}
func webPacket(_ data:Data){
    guard onlineWeb || webTest else{return}
    let f=String(decoding:data,as:UTF8.self).split(separator:" ",maxSplits:1)
    guard f.count==2,let tag=Int(f[0]) else{return}
    if f[1]=="close" {
        if let page=pages.removeValue(forKey:tag),let b=page.browser {
            page.relinquishFocus(b)
            b.stopLoading()
            b.removeFromSuperview()
        }
        return
    }
    if pages[tag]==nil && pages.count<8 {pages[tag]=Page(tag)}
    pages[tag]?.handle(String(f[1]))
}

class Handler:NSObject,NSWindowDelegate {
    func windowDidResize(_ notification:Notification){ for page in pages.values {page.update()} }
    var closed=false
    func windowWillClose(_ notification: Notification) {
        closed=true;try? input.fileHandleForWriting.close()
        DispatchQueue.main.asyncAfter(deadline:.now()+6){NSApp.terminate(nil)}
    }
}
let app=NSApplication.shared
app.setActivationPolicy(.regular)
let size=min((NSScreen.main?.visibleFrame.height ?? 900)-88,832)
let view=Display(frame:NSRect(x:0,y:0,width:size*768/1664,height:size))
view.imageScaling = .scaleAxesIndependently
let win=NSWindow(contentRect:view.bounds,styleMask:[.titled,.closable,.miniaturizable,.resizable],backing:.buffered,defer:false)
let handler=Handler()
win.delegate=handler;win.isReleasedWhenClosed=false
win.contentView=view;win.contentAspectRatio=view.bounds.size
view.configureDisplay()
win.title="APKSim · 启动中";win.center()
#if APKSIM_DESKTOP
win.title = playerName + " · 启动中"
if let screen = NSScreen.main, let slot = Int(ProcessInfo.processInfo.environment["APKSIM_WINDOW_SLOT"] ?? "") {
    let area = screen.visibleFrame
    let width = min((area.width - 40) / 4, view.bounds.width)
    win.setContentSize(NSSize(width: width, height: width * 1664 / 768))
    win.setFrameTopLeftPoint(NSPoint(x: area.minX + 5 + CGFloat(slot % 4) * area.width / 4,
                                      y: area.maxY - 6 - CGFloat(slot / 4 % 5) * 28))
}
#endif
win.makeKeyAndOrderFront(nil);win.makeFirstResponder(view)
app.activate(ignoringOtherApps:true)
proc.executableURL=URL(fileURLWithPath:CommandLine.arguments[1])
proc.arguments=Array(CommandLine.arguments.dropFirst(2))
proc.standardInput=input;proc.standardOutput=output
try proc.run()
DispatchQueue.global(qos:.userInitiated).async {
    let pipe=output.fileHandleForReading
    func take(_ n:Int)->Data?{
        var d=Data()
        while d.count<n {let incoming=pipe.readData(ofLength:n-d.count);if incoming.isEmpty{return nil};d.append(incoming)}
        return d
    }
    func integer(_ d:Data)->Int {d.reduce(0){$0*256+Int($1)}}
    while let prefix=take(4){
        let n=integer(prefix)
        if n & 0x80000000 != 0 {
            let length=n & 0x7fffffff
            guard length<5000000,let payload=take(length) else{break}
            DispatchQueue.main.sync {webPacket(payload)}
            continue
        }
        guard n>20,n<=16777216,let d=take(n) else{break}
        let x=integer(d[0..<4]),y=integer(d[4..<8])
        let w=x>>16==0 ? x&0xffff : x>>16,h=y>>16==0 ? y&0xffff : y>>16
        DispatchQueue.main.sync {
            if !handler.closed { view.receive(d.dropFirst(20), width: w, height: h) }
        }
    }
    proc.waitUntilExit()
    DispatchQueue.main.async {
        if !handler.closed && proc.terminationStatus != 0 {
            let alert=NSAlert();alert.messageText="APKSim 已停止";alert.informativeText="退出码 \(proc.terminationStatus)。请查看启动日志。";alert.runModal()
        }
        NSApp.terminate(nil)
    }
}
app.run()
