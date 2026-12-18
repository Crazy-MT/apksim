import AppKit
import UniformTypeIdentifiers
import Virtualization

final class DropZone: NSView {
  var open: (([URL]) -> Void)?
  func apk(_ sender: NSDraggingInfo) -> [URL]? {
    guard
      let files = sender.draggingPasteboard.readObjects(
        forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly: true]) as? [URL],
      !files.isEmpty, files.allSatisfy({ $0.pathExtension.lowercased() == "apk" })
    else { return nil }
    return files
  }
  override func draggingEntered(_ sender: NSDraggingInfo) -> NSDragOperation {
    guard apk(sender) != nil else { return [] }
    layer?.borderWidth = 3
    return .copy
  }
  override func draggingExited(_ sender: NSDraggingInfo?) { layer?.borderWidth = 1 }
  override func performDragOperation(_ sender: NSDraggingInfo) -> Bool {
    layer?.borderWidth = 1
    guard let url = apk(sender) else { return false }
    open?(url)
    return true
  }
}

final class Desktop: NSObject, NSApplicationDelegate {
  let window = NSWindow(
    contentRect: NSRect(x: 0, y: 0, width: 490, height: 524),
    styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
  let metal = NSButton(checkboxWithTitle: "GPU 加速", target: nil, action: nil)
  let online = NSButton(checkboxWithTitle: "允许联网", target: nil, action: nil)
  let persist = NSButton(checkboxWithTitle: "保留应用数据", target: nil, action: nil)
  let status = NSTextField(labelWithString: "请仅运行可信的 APK · 32 位支持为实验功能")
  struct Session {
    let process: Process
    let slot: Int
    let settings: String
  }
  var sessions = [URL: Session]()
  var logs = [URL: URL]()
  var lastLog: URL?
  var recent = (UserDefaults.standard.stringArray(forKey: "recentAPKs") ?? []).map { URL(fileURLWithPath: $0) }
  var pending = [URL]()
  let rows = NSStackView()
  let scroll = NSScrollView(frame: NSRect(x: 18, y: 42, width: 454, height: 228))
  var quitting = false
  var ready = false
  func applicationDidFinishLaunching(_ notification: Notification) {
    let menu = NSMenu()
    let actions = menu.addItem(withTitle: "APKSim", action: nil, keyEquivalent: "")
    let submenu = NSMenu()
    submenu.addItem(withTitle: "打开 APK…", action: #selector(choose), keyEquivalent: "o").target =
      self
    submenu.addItem(withTitle: "查看运行日志", action: #selector(showLog), keyEquivalent: "l").target =
      self
    submenu.addItem(.separator())
    submenu.addItem(
      withTitle: "退出 APKSim", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
    actions.submenu = submenu
    NSApp.mainMenu = menu
    window.title = "APKSim"
    window.isReleasedWhenClosed = false
    let content = window.contentView!
    let drop = DropZone(frame: NSRect(x: 24, y: 329, width: 442, height: 174))
    drop.wantsLayer = true
    drop.layer?.cornerRadius = 18
    drop.layer?.borderWidth = 1
    drop.layer?.borderColor = NSColor.controlAccentColor.withAlphaComponent(0.45).cgColor
    drop.layer?.backgroundColor = NSColor.controlAccentColor.withAlphaComponent(0.055).cgColor
    drop.registerForDraggedTypes([.fileURL])
    drop.open = { [weak self] in self?.launch($0) }
    content.addSubview(drop)
    let symbol = NSImageView(
      image: NSImage(systemSymbolName: "arrow.down.app", accessibilityDescription: nil)!)
    symbol.contentTintColor = .controlAccentColor
    symbol.symbolConfiguration = .init(pointSize: 38, weight: .medium)
    let title = NSTextField(labelWithString: "拖入一个或多个 APK")
    title.font = .systemFont(ofSize: 22, weight: .semibold)
    let button = NSButton(title: "选择 APK…", target: self, action: #selector(choose))
    button.bezelStyle = .rounded
    button.controlSize = .large
    button.keyEquivalent = "\r"
    let stack = NSStackView(views: [symbol, title, button])
    stack.orientation = .vertical
    stack.spacing = 16
    stack.translatesAutoresizingMaskIntoConstraints = false
    stack.distribution = .gravityAreas
    drop.addSubview(stack)
    NSLayoutConstraint.activate([
      stack.centerXAnchor.constraint(equalTo: drop.centerXAnchor),
      stack.centerYAnchor.constraint(equalTo: drop.centerYAnchor),
    ])
    metal.state = .on
    persist.state = .on
    persist.toolTip = "数据按 APK 文件内容隔离，更换版本会使用新的数据目录"
    let options = NSStackView(views: [metal, online, persist])
    options.frame = NSRect(x: 56, y: 286, width: 378, height: 24)
    options.distribution = .equalSpacing
    content.addSubview(options)
    status.frame = NSRect(x: 20, y: 12, width: 450, height: 21)
    status.alignment = .center
    status.textColor = .secondaryLabelColor
    status.lineBreakMode = .byTruncatingMiddle
    content.addSubview(status)
    rows.orientation = .vertical
    rows.spacing = 6
    scroll.hasVerticalScroller = true
    scroll.drawsBackground = false
    scroll.documentView = rows
    content.addSubview(scroll)
    refresh()
    window.center()
    ready = true
    present()
    let paths = CommandLine.arguments.dropFirst().filter { $0.lowercased().hasSuffix(".apk") }
    launch(pending + paths.map { URL(fileURLWithPath: $0) })
    pending.removeAll()
  }

  func refresh() {
    for row in rows.arrangedSubviews { rows.removeArrangedSubview(row); row.removeFromSuperview() }
    let files = sessions.keys.sorted { sessions[$0]!.slot < sessions[$1]!.slot } + recent.filter { sessions[$0] == nil }
    for file in files {
      let active = sessions[file]
      let label = NSTextField(labelWithString: file.lastPathComponent)
      label.lineBreakMode = .byTruncatingMiddle
      label.toolTip = file.path
      label.widthAnchor.constraint(equalToConstant: 198).isActive = true
      let info = NSTextField(labelWithString: active?.settings ?? "最近打开")
      info.font = .systemFont(ofSize: 11)
      info.textColor = active == nil ? .secondaryLabelColor : .systemGreen
      info.widthAnchor.constraint(equalToConstant: 88).isActive = true
      let row = NSStackView(views: [label, info])
      row.spacing = 3
      for title in [active == nil ? "启动" : "显示", active == nil ? "移除" : "停止", "日志"] {
        let button = NSButton(title: title, target: self, action: #selector(action(_:)))
        button.controlSize = .small
        button.toolTip = file.path
        button.isEnabled = title != "日志" || logs[file] != nil
        row.addArrangedSubview(button)
      }
      rows.addArrangedSubview(row)
    }
    if files.isEmpty { rows.addArrangedSubview(NSTextField(labelWithString: "在这里管理运行窗口和最近打开的应用")) }
    rows.frame.size = NSSize(width: 436, height: max(228, CGFloat(files.count * 34)))
    rows.distribution = .fillEqually
    rows.scroll(NSPoint(x: 0, y: rows.frame.height - 228))
  }

  @objc func action(_ button: NSButton) {
    guard let path = button.toolTip else { return }
    let file = URL(fileURLWithPath: path)
    switch button.title {
    case "停止": if let p = sessions[file]?.process, p.isRunning { p.terminate() }
    case "显示", "启动": launch([file])
    case "日志": if let log = logs[file] { NSWorkspace.shared.open(log) }
    case "移除":
      recent.removeAll { $0 == file }
      UserDefaults.standard.set(recent.map(\.path), forKey: "recentAPKs")
      refresh()
    default: break
    }
  }
  func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
    present()
    return true
  }
  func present() {
    window.makeKeyAndOrderFront(nil)
    NSApp.activate(ignoringOtherApps: true)
  }
  func application(_ application: NSApplication, open urls: [URL]) {
    if ready { launch(urls) } else { pending += urls }
  }
  @objc func showLog() { if let log = lastLog { NSWorkspace.shared.open(log) } }
  @objc func choose() {
    let panel = NSOpenPanel()
    panel.allowsMultipleSelection = true
    panel.allowedContentTypes = [UTType(filenameExtension: "apk")!]
    panel.beginSheetModal(for: window) { [weak self] response in
      if response == .OK { self?.launch(panel.urls) }
    }
  }
  func launch(_ files: [URL]) {
    guard !files.isEmpty else { return }
    status.stringValue = ""
    for file in files { start(file) }
    refresh()
    if status.stringValue.isEmpty { status.stringValue = "运行中 · \(sessions.count) 个窗口" }
  }
  func start(_ file: URL) {
    let url = URL(fileURLWithPath: file.path).resolvingSymlinksInPath()
    if let session = sessions[url] {
      NSRunningApplication(processIdentifier: session.process.processIdentifier)?.activate(options: [])
      return
    }
    guard VZVirtualMachine.isSupported else {
      status.stringValue = "此 Mac 不支持虚拟化"
      return
    }
    guard file.isFileURL, url.pathExtension.lowercased() == "apk" else {
      status.stringValue = "请选择 .apk 文件"
      return
    }
    guard
      (try? url.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) == true,
      let reader = try? FileHandle(forReadingFrom: url),
      reader.readData(ofLength: 4) == Data([80, 75, 3, 4])
    else {
      status.stringValue = "无法读取 " + url.lastPathComponent
      return
    }
    try? reader.close()
    let dir = Bundle.main.executableURL!.deletingLastPathComponent()
    var args = [dir.appendingPathComponent("Runner").path, url.path, "APKSIM_MAC_WEB=1"]
    if metal.state == .off { args.append("cpu") }
    if online.state == .on { args.append("bridge") }
    if persist.state == .on { args.append("persist") }
    let child = Process()
    child.executableURL = dir.appendingPathComponent("Window")
    child.arguments = args
    let slot = (0...sessions.count).first { i in !sessions.values.contains { $0.slot == i } }!
    var env = ProcessInfo.processInfo.environment
    env["APKSIM_WINDOW_SLOT"] = String(slot)
    child.environment = env
    do {
      let fm = FileManager.default
      let folder = fm.urls(for: .libraryDirectory, in: .userDomainMask)[0].appendingPathComponent("Logs/APKSim")
      try fm.createDirectory(at: folder, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
      let log = folder.appendingPathComponent(UUID().uuidString + ".log")
      fm.createFile(atPath: log.path, contents: nil, attributes: [.posixPermissions: 0o600])
      let handle = try FileHandle(forWritingTo: log)
      defer { try? handle.close() }
      child.standardError = handle
      child.terminationHandler = { [weak self] proc in
        DispatchQueue.main.async {
          guard let self, self.sessions[url]?.process === proc else { return }
          self.sessions[url] = nil
          self.status.stringValue = "已停止 " + url.lastPathComponent + " · 仍在运行 \(self.sessions.count) 个"
          self.refresh()
          if self.sessions.isEmpty && !self.quitting { self.present() }
        }
      }
      try handle.write(contentsOf: Data(("APKSim " + url.lastPathComponent + " · slot " + String(slot) + "\n").utf8))
      try child.run()
      lastLog = log
      logs[url] = log
      let settings = (metal.state == .on ? "GPU" : "CPU") + (online.state == .on ? " · 联网" : " · 离线")
      sessions[url] = Session(process: child, slot: slot, settings: settings)
      recent.removeAll { $0 == url }
      recent.insert(url, at: 0)
      recent = Array(recent.prefix(24))
      UserDefaults.standard.set(recent.map(\.path), forKey: "recentAPKs")
    } catch { status.stringValue = error.localizedDescription }
  }
  func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
    sessions.isEmpty
  }
  func applicationWillTerminate(_ notification: Notification) {
    quitting = true
    for session in sessions.values where session.process.isRunning { session.process.terminate() }
  }
}
let app = NSApplication.shared
let delegate = Desktop()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
