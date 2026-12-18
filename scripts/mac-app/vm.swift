import CryptoKit
import Foundation
import Virtualization

let base = Bundle.main.executableURL!.deletingLastPathComponent()
let resources = base.deletingLastPathComponent().appendingPathComponent("Resources")
let fm = FileManager.default
let temp = fm.temporaryDirectory.appendingPathComponent("APKSim-" + UUID().uuidString)
let gpu = Process()
var dataLock: Int32 = -1
var vm: VZVirtualMachine!
func finish(_ status: Int32) -> Never {
  if gpu.isRunning { gpu.terminate() }
  try? fm.removeItem(at: temp)
  exit(status)
}
class Observer: NSObject, VZVirtualMachineDelegate {
  func guestDidStop(_ virtualMachine: VZVirtualMachine) { finish(guestStatus) }
  func virtualMachine(_ virtualMachine: VZVirtualMachine, didStopWithError error: Error) {
    NSLog("VM stopped: %@", error.localizedDescription)
    finish(1)
  }
}
var guestStatus: Int32 = 1
let observer = Observer()
let console = Pipe()
let listener = VZVirtioSocketListener()
final class Channels: NSObject, VZVirtioSocketListenerDelegate {
  var connections: [UInt32: VZVirtioSocketConnection] = [:]
  func listener(
    _ listener: VZVirtioSocketListener,
    shouldAcceptNewConnection connection: VZVirtioSocketConnection,
    from socketDevice: VZVirtioSocketDevice
  ) -> Bool {
    let port = connection.destinationPort
    guard connections[port] == nil else { return false }
    connections[port] = connection
    let fd = connection.fileDescriptor
    _ = fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) & ~O_NONBLOCK)
    if port == 7453 {
      gpu.executableURL = base.appendingPathComponent("AngleHost")
      gpu.arguments = [base.deletingLastPathComponent().appendingPathComponent("Frameworks").path]
      gpu.standardInput = FileHandle(fileDescriptor: dup(fd), closeOnDealloc: true)
      gpu.standardOutput = FileHandle(fileDescriptor: dup(fd), closeOnDealloc: true)
      do { try gpu.run() } catch {
        NSLog("ANGLE: %@", error as NSError)
        return false
      }
    } else {
      forward(STDIN_FILENO, fd)
      forward(fd, STDOUT_FILENO)
    }
    return true
  }
  func forward(_ src: Int32, _ dst: Int32) {
    DispatchQueue.global(qos: .userInitiated).async {
      var data = [UInt8](repeating: 0, count: 131072)
      while true {
        let n = read(src, &data, data.count)
        if n < 0 && errno == EINTR { continue }
        if n <= 0 { break }
        var sent = 0
        while sent < n {
          let count = data.withUnsafeBytes { write(dst, $0.baseAddress! + sent, n - sent) }
          if count < 0 && errno == EINTR { continue }
          if count <= 0 { return }
          sent += count
        }
      }
      if src == STDIN_FILENO { DispatchQueue.main.async { finish(0) } }
    }
  }
}
let channels = Channels()
let parent = getppid()
let watchdog = DispatchSource.makeTimerSource(queue: .main)
watchdog.schedule(deadline: .now() + 1, repeating: 1)
watchdog.setEventHandler { if getppid() != parent { finish(0) } }
watchdog.resume()
signal(SIGPIPE, SIG_IGN)

let shutdown = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
signal(SIGTERM, SIG_IGN)
shutdown.setEventHandler { finish(0) }
shutdown.resume()
func start() throws {
  let args = CommandLine.arguments
  guard args.count >= 3 else { finish(2) }
  let config = VZVirtualMachineConfiguration()
  config.cpuCount = min(4, VZVirtualMachineConfiguration.maximumAllowedCPUCount)
  config.memorySize = 4096 * 1024 * 1024
  let boot = VZLinuxBootLoader(kernelURL: resources.appendingPathComponent("kernel"))
  boot.initialRamdiskURL = resources.appendingPathComponent("boot.gz")
  let online = args.contains("bridge")
  let metal = !args.contains("cpu")
  boot.commandLine =
    "console=hvc0 rdinit=/start quiet panic=-1" + (online ? " online=1" : "")
    + (metal ? " angle=1" : "")
  config.bootLoader = boot
  try fm.createDirectory(
    at: temp, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
  let disk = temp.appendingPathComponent("root.img")
  try fm.copyItem(at: resources.appendingPathComponent("root.img"), to: disk)
  try fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: disk.path)
  config.storageDevices = [
    VZVirtioBlockDeviceConfiguration(
      attachment: try VZDiskImageStorageDeviceAttachment(url: disk, readOnly: false))
  ]
  let inbox = temp.appendingPathComponent("inbox")
  try fm.createDirectory(at: inbox, withIntermediateDirectories: false)
  try fm.copyItem(
    at: URL(fileURLWithPath: args[1]).resolvingSymlinksInPath(),
    to: inbox.appendingPathComponent("live.apk"))
  let share = VZVirtioFileSystemDeviceConfiguration(tag: "apk")
  share.share = VZSingleDirectoryShare(directory: VZSharedDirectory(url: inbox, readOnly: true))
  config.directorySharingDevices = [share]
  if args.contains("persist") {
    // Keep unrelated and differently signed APKs out of each other's data.
    let file = try FileHandle(forReadingFrom: inbox.appendingPathComponent("live.apk"))
    var hash = SHA256()
    while let chunk = try file.read(upToCount: 1_048_576), !chunk.isEmpty {
      hash.update(data: chunk)
    }
    try file.close()
    let key = hash.finalize().map { String(format: "%02x", $0) }.joined()
    let data = fm.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
      .appendingPathComponent("APKSim/Data/" + key)
    try fm.createDirectory(
      at: data, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
    let lockPath = data.deletingLastPathComponent().appendingPathComponent(key + ".lock")
    dataLock = open(lockPath.path, O_CREAT | O_RDWR | O_NOFOLLOW | O_CLOEXEC, 0o600)
    guard dataLock >= 0, flock(dataLock, LOCK_EX | LOCK_NB) == 0 else {
      NSLog("APKSim: 无法独占应用数据，请关闭同一 APK 的其他窗口或取消保留应用数据")
      finish(1)
    }
    let store = VZVirtioFileSystemDeviceConfiguration(tag: "appdata")
    store.share = VZSingleDirectoryShare(directory: VZSharedDirectory(url: data, readOnly: false))
    config.directorySharingDevices.append(store)
    boot.commandLine += " persist=1"
  }
  config.entropyDevices = [VZVirtioEntropyDeviceConfiguration()]
  if online {
    let network = VZVirtioNetworkDeviceConfiguration()
    network.attachment = VZNATNetworkDeviceAttachment()
    config.networkDevices = [network]
  }
  let serial = VZVirtioConsoleDeviceSerialPortConfiguration()
  serial.attachment = VZFileHandleSerialPortAttachment(
    fileHandleForReading: nil, fileHandleForWriting: console.fileHandleForWriting)
  config.serialPorts = [serial]
  config.socketDevices = [VZVirtioSocketDeviceConfiguration()]
  try config.validate()
  console.fileHandleForReading.readabilityHandler = { handle in
    let data = handle.availableData
    FileHandle.standardError.write(data)
    if String(decoding: data, as: UTF8.self).contains("APKSim-done") {
      DispatchQueue.main.async { guestStatus = 0 }
    }
  }
  vm = VZVirtualMachine(configuration: config)
  vm.delegate = observer
  listener.delegate = channels
  let vsock = vm.socketDevices[0] as! VZVirtioSocketDevice
  vsock.setSocketListener(listener, forPort: 7452)
  if metal { vsock.setSocketListener(listener, forPort: 7453) }
  vm.start { result in
    if case .failure(let error) = result {
      NSLog("Boot: %@", error as NSError)
      finish(1)
    }
  }
}
do { try start() } catch {
  NSLog("APKSim: %@", error as NSError)
  finish(1)
}
dispatchMain()
