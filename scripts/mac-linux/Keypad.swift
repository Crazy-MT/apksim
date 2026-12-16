import AppKit
import Darwin
signal(SIGPIPE,SIG_IGN)
let app=NSApplication.shared
let panel=NSPanel(contentRect:NSRect(x:0,y:0,width:270,height:308),styleMask:[.titled,.closable,.nonactivatingPanel],backing:.buffered,defer:false)
panel.title="APKSim · 数字键盘"
panel.isFloatingPanel=true
panel.hidesOnDeactivate=false
panel.isReleasedWhenClosed=false
let pipe=Pipe(), proc=Process()
proc.executableURL=URL(fileURLWithPath:CommandLine.arguments[1])
proc.arguments=["exec","-i",ProcessInfo.processInfo.environment["APKSIM_CONTAINER"] ?? "apksim-arm64","python3","-u","-c","""
import sys,socket
with socket.create_connection(("127.0.0.1",7451)) as c, c.makefile("rb") as responses:
    for key in sys.stdin.buffer:
        if key in [b'key DEL\\n', b'key ENTER\\n'] or (len(key)==7 and key.startswith(b'type ') and key[5:6].isdigit()):
            c.sendall(key)
            if not responses.readline(): break
"""]
proc.standardInput=pipe
proc.standardOutput=FileHandle.nullDevice
proc.standardError=FileHandle.nullDevice
proc.terminationHandler={_ in DispatchQueue.main.async {NSApp.terminate(nil)}}
class Pad:NSObject,NSWindowDelegate {
    @objc func press(_ b:NSButton){
        let key=b.tag<10 ? "type \(b.tag)" : (b.tag==10 ? "key DEL":"key ENTER")
        try? pipe.fileHandleForWriting.write(contentsOf:Data((key+"\n").utf8))
    }
    func windowWillClose(_ n:Notification){try? pipe.fileHandleForWriting.close();NSApp.terminate(nil)}
}
let delegate=Pad()
panel.delegate=delegate
for (i,k) in [1,2,3,4,5,6,7,8,9,10,0,11].enumerated(){
    let b=NSButton(title:k==10 ? "⌫" : k==11 ? "回车" : String(k),target:delegate,action:#selector(Pad.press(_:)))
    b.tag=k
    b.bezelStyle = .regularSquare
    b.font = .systemFont(ofSize:22,weight:.medium)
    b.frame=NSRect(x:12+i%3*84,y:12+(3-i/3)*72,width:78,height:66)
    panel.contentView?.addSubview(b)
}
let screen=NSScreen.main!.visibleFrame
panel.setFrameOrigin(NSPoint(x:min(screen.maxX-280,screen.midX+216),y:screen.midY-154))
app.setActivationPolicy(.accessory)
try proc.run()
panel.orderFrontRegardless()
app.run()
