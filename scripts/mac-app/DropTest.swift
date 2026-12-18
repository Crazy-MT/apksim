// Run with test-drop.sh. Use a unique pasteboard, never the user's clipboard.
final class Drag: NSObject, NSDraggingInfo {
  let draggingPasteboard = NSPasteboard.withUniqueName()
  var draggingDestinationWindow: NSWindow? { nil }
  var draggingSourceOperationMask: NSDragOperation { .copy }
  var draggingLocation: NSPoint { .zero }
  var draggedImageLocation: NSPoint { .zero }
  var draggedImage: NSImage? { nil }
  var draggingSource: Any? { nil }
  var draggingSequenceNumber: Int { 1 }
  func slideDraggedImage(to: NSPoint) {}
  var draggingFormation: NSDraggingFormation = .none
  var animatesToDestination = false
  var numberOfValidItemsForDrop = 1
  func enumerateDraggingItems(options: NSDraggingItemEnumerationOptions, for: NSView?,
    classes: [AnyClass], searchOptions: [NSPasteboard.ReadingOptionKey: Any] = [:],
    using: (NSDraggingItem, Int, UnsafeMutablePointer<ObjCBool>) -> Void) {}
  var springLoadingHighlight: NSSpringLoadingHighlight { .none }
  func resetSpringLoading() {}
}

let _ = NSApplication.shared
let drop = DropZone()
let drag = Drag()
var received = [URL]()
drop.open = { received += $0 }
let file = URL(fileURLWithPath:CommandLine.arguments[1]).standardizedFileURL
let other = file.deletingPathExtension().appendingPathExtension("txt")
let batch = [file] + (1...3).map { file.deletingLastPathComponent().appendingPathComponent("test-\($0).APK") }
for items in [[other],[file,other],[file],batch] {
    drag.draggingPasteboard.clearContents()
    precondition(drag.draggingPasteboard.writeObjects(items as [NSURL]))
    let valid = items == [file] || items == batch
    precondition(drop.draggingEntered(drag) == (valid ? .copy : []))
    precondition(drop.performDragOperation(drag) == valid)
}
precondition(received == [file] + batch)
drag.draggingPasteboard.releaseGlobally()
print("PASS single APK, non-APK, multiple files")
