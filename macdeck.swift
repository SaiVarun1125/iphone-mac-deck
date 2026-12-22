// Mac Deck's only program that needs Accessibility: media keys, a few shortcuts, and WhatsApp's chat list (names only).
//   macdeck up|down|play|next|prev      -> the Mac's volume and media keys
//   macdeck key <cmd|cmd+shift|...> <x> -> one shortcut, always with a modifier, only the keys listed below
//   macdeck list | open <name> | new    -> WhatsApp: chat names / open that chat / press New chat
//   macdeck chat | send <name>          -> WhatsApp: name of the open chat / send stdin's text, only if <name> is still open
// Exit: 0 ok, 1 not found, 2 no Accessibility permission.
// Build: swiftc -O macdeck.swift -o macdeck
// NOTE: macOS ties the permission to this exact file. After any rebuild, remove macdeck from the Accessibility list and allow it again.
import AppKit
import ApplicationServices

func attr(_ e: AXUIElement, _ name: String) -> AnyObject? {
    var v: AnyObject?
    return AXUIElementCopyAttributeValue(e, name as CFString, &v) == .success ? v : nil
}
func str(_ e: AXUIElement, _ name: String) -> String { attr(e, name) as? String ?? "" }
func kids(_ e: AXUIElement) -> [AXUIElement] { attr(e, kAXChildrenAttribute) as? [AXUIElement] ?? [] }

func find(_ e: AXUIElement, id: String) -> AXUIElement? {
    if str(e, "AXIdentifier") == id { return e }
    for k in kids(e) { if let hit = find(k, id: id) { return hit } }
    return nil
}

// WhatsApp puts invisible direction marks in its labels; drop them so names compare and display cleanly.
func clean(_ s: String) -> String {
    let marks: Set<UInt32> = [0x200E, 0x200F, 0x202A, 0x202B, 0x202C, 0x2066, 0x2067, 0x2068, 0x2069]
    return String(String.UnicodeScalarView(s.unicodeScalars.filter { !marks.contains($0.value) }))
        .replacingOccurrences(of: "\n", with: " ").trimmingCharacters(in: .whitespaces)
}

// A chat row has a name and a value (its last message). Role is no guide: the open chat is static text, others are buttons.
func rows(_ e: AXUIElement) -> [(String, AXUIElement)] {
    // "Mom, 3 unread messages" -> "Mom". ponytail: English WhatsApp only; other languages keep the suffix.
    let name = clean(str(e, kAXDescriptionAttribute))
        .replacingOccurrences(of: "\\s*,\\s*[0-9,.]+\\+? unread messages?$", with: "", options: .regularExpression)
    if !name.isEmpty && !str(e, kAXValueAttribute).isEmpty { return [(name, e)] }
    return kids(e).flatMap(rows)
}

func fail(_ code: Int32, _ msg: String) -> Never {
    FileHandle.standardError.write((msg + "\n").data(using: .utf8)!)
    exit(code)
}

let args = CommandLine.arguments
guard args.count >= 2 else { fail(1, "see the top of macdeck.swift") }
// These may show macOS's own request, which also adds macdeck to the list; volume and "list" stay quiet.
let ask = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: ["key", "open", "new", "send"].contains(args[1])] as CFDictionary
guard AXIsProcessTrustedWithOptions(ask) else { fail(2, "not allowed assistive access") }  // wording matches permission_hint()
let media: [String: Int] = ["up": 0, "down": 1, "play": 16, "next": 17, "prev": 18]  // NX_KEYTYPE_*
if let key = media[args[1]] {
    func send(_ down: Bool) {
        NSEvent.otherEvent(with: .systemDefined, location: .zero, modifierFlags: NSEvent.ModifierFlags(rawValue: down ? 0xa00 : 0xb00),
                           timestamp: 0, windowNumber: 0, context: nil, subtype: 8,
                           data1: (key << 16) | ((down ? 0xa : 0xb) << 8), data2: -1)?.cgEvent?.post(tap: .cghidEventTap)
    }
    send(true); usleep(40_000); send(false)  // without the gap macOS misses the press
    exit(0)
}

// ponytail: key positions of a US/QWERTY keyboard; other layouts need their own table.
let codes: [String: CGKeyCode] = ["c": 8, "f": 3, "k": 40, "l": 37, "n": 45, "t": 17, "v": 9, "y": 16, "1": 18, "2": 19, "3": 20, "4": 21, "5": 23]
let mods: [String: CGEventFlags] = ["cmd": .maskCommand, "shift": .maskShift, "opt": .maskAlternate, "ctrl": .maskControl]
func shortcut(_ with: String, _ key: String) {
    let flags = with.split(separator: "+").compactMap { mods[String($0)] }
    guard let code = codes[key], !flags.isEmpty else { fail(1, "unknown shortcut") }
    usleep(400_000)  // let the app come to the front
    for down in [true, false] {
        let e = CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: down)
        e?.flags = CGEventFlags(flags)
        e?.post(tap: .cghidEventTap)
        usleep(40_000)
    }
}
if args[1] == "key", args.count == 4 { shortcut(args[2], args[3]); exit(0) }
func whatsapp() -> NSRunningApplication? { NSRunningApplication.runningApplications(withBundleIdentifier: "net.whatsapp.WhatsApp").first }
for _ in 0..<15 where whatsapp() == nil { usleep(200_000) }  // the tile may have only just launched it
guard let app = whatsapp() else { fail(1, "WhatsApp is not running") }
let root = AXUIElementCreateApplication(app.processIdentifier)
AXUIElementSetMessagingTimeout(root, 2)

func window(_ id: String) -> AXUIElement? {  // waits up to 3 s: the deck asks while WhatsApp is still opening
    for _ in 0..<15 {
        if let hit = windowNow(id) { return hit }
        usleep(200_000)
    }
    return nil
}
func windowNow(_ id: String) -> AXUIElement? {
    (attr(root, kAXWindowsAttribute) as? [AXUIElement] ?? []).lazy.compactMap { find($0, id: id) }.first
}
func press(_ e: AXUIElement) { if AXUIElementPerformAction(e, kAXPressAction as CFString) != .success { fail(1, "press failed") } }

switch args[1] {
case "list":
    guard let list = window("ChatListView_TableView") else { fail(1, "no chat list on screen") }
    for (name, _) in rows(list) { print(name) }
case "open" where args.count == 3:
    if let c = windowNow("PickerView_CloseButton") { press(c) }  // the New chat picker hides the chat list
    guard let list = window("ChatListView_TableView"), let hit = rows(list).first(where: { $0.0 == args[2] })
    else { fail(1, "chat not on screen") }
    if attr(hit.1, kAXSelectedAttribute) as? Bool != true { press(hit.1) }  // already open: nothing to press
case "new":
    guard let b = window("NavigationBar_NewChatButton") else { fail(1, "no New chat button on screen") }
    press(b)
case "chat":
    guard let h = windowNow("NavigationBar_HeaderViewButton") else { fail(1, "no chat open") }
    print(clean(str(h, kAXDescriptionAttribute)))
case "send" where args.count == 3:
    let text = String(data: FileHandle.standardInput.readDataToEndOfFile(), encoding: .utf8) ?? ""
    guard !text.isEmpty, !text.unicodeScalars.contains(where: { $0.value < 32 }) else { fail(1, "Nothing to send") }
    func rightChat() -> Bool { windowNow("NavigationBar_HeaderViewButton").map { clean(str($0, kAXDescriptionAttribute)) } == args[2] }
    func typed() -> String { windowNow("ChatBar_ComposerTextView").map { str($0, kAXValueAttribute) } ?? "" }
    guard rightChat(), let box = windowNow("ChatBar_ComposerTextView") else { fail(1, "Not sent: a different chat is open on the Mac") }
    guard typed().isEmpty else { fail(1, "Not sent: there is an unsent draft in this chat on the Mac") }
    AXUIElementSetAttributeValue(box, kAXFocusedAttribute as CFString, kCFBooleanTrue)
    usleep(150_000)
    // Typed straight to WhatsApp's process, so it can't land in another app. One event carries about 20 UTF-16 units.
    var chunk = ""
    func flush() {
        let u = Array(chunk.utf16)
        for down in [true, false] where !u.isEmpty {
            let e = CGEvent(keyboardEventSource: nil, virtualKey: 0, keyDown: down)
            e?.keyboardSetUnicodeString(stringLength: u.count, unicodeString: u)
            e?.postToPid(app.processIdentifier)
            usleep(12_000)
        }
        chunk = ""
    }
    for c in text { if chunk.utf16.count + String(c).utf16.count > 16 { flush() }; chunk.append(c) }
    flush()
    for _ in 0..<20 where typed() != text { usleep(100_000) }
    guard typed() == text else { fail(1, "Not sent: check the text in WhatsApp on the Mac") }
    guard rightChat(), let send = windowNow("ChatBar_SendButton") else { fail(1, "Not sent: the chat changed on the Mac") }
    press(send)
default: fail(1, "see the top of macdeck.swift")
}
