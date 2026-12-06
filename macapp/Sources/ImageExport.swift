import AppKit
import UniformTypeIdentifiers
import WebKit

/// The one thing the story can ask of the app: put a picture of a card on the
/// clipboard, save it where you choose, or hand it to the share menu. The reply
/// comes once that is over, so that the story can wait.
@MainActor
final class ImageExport: NSObject, WKScriptMessageHandlerWithReply,
                         @preconcurrency NSSharingServicePickerDelegate,
                         NSSharingServiceDelegate {
    static let name = "imageExport"
    static let fileName = "iMessage Wrapped.png"

    /// The smoke test uses a private one: yours is never touched by a test.
    var pasteboard = NSPasteboard.general

    private let story: URL
    private var reply: ((Any?, String?) -> Void)?
    private var shared: URL? // the temporary folder of the picture being shared
    private var picker: NSSharingServicePicker?

    init(story: URL) {
        self.story = story
    }

    func userContentController(_ controller: WKUserContentController,
                               didReceive message: WKScriptMessage,
                               replyHandler: @escaping @MainActor @Sendable (Any?, String?) -> Void) {
        guard isFromStory(message.frameInfo), let view = message.webView,
              let request = ExportRequest.parse(message.body) else {
            replyHandler(nil, "refused")
            return
        }
        // Whatever was still open is over.
        finish("cancelled")
        reply = replyHandler
        switch request.action {
        case .copy:
            copy(request.png)
        case .save:
            save(request.png, from: view)
        case .share:
            share(request.png, from: view)
        }
    }

    /// Answer the request in hand, and delete its temporary file.
    func finish(_ result: String?) {
        if let shared { try? FileManager.default.removeItem(at: shared) }
        shared = nil
        picker = nil
        guard let reply else { return }
        self.reply = nil
        reply(result, result == nil ? "failed" : nil)
    }

    private func isFromStory(_ frame: WKFrameInfo) -> Bool {
        guard frame.isMainFrame, let url = frame.request.url, url.isFileURL else { return false }
        return url.resolvingSymlinksInPath().path == story.resolvingSymlinksInPath().path
    }

    private func copy(_ png: Data) {
        pasteboard.clearContents()
        finish(pasteboard.setData(png, forType: .png) ? "copied" : nil)
    }

    private func save(_ png: Data, from view: WKWebView) {
        guard let window = view.window, window.attachedSheet == nil else {
            finish(nil)
            return
        }
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.png]
        panel.nameFieldStringValue = Self.fileName
        panel.canCreateDirectories = true
        panel.beginSheetModal(for: window) { [weak self] response in
            MainActor.assumeIsolated {
                guard response == .OK, let url = panel.url else {
                    self?.finish("cancelled")
                    return
                }
                do {
                    try png.write(to: url, options: .atomic)
                    self?.finish("saved")
                } catch {
                    self?.finish(nil)
                }
            }
        }
    }

    private func share(_ png: Data, from view: WKWebView) {
        guard view.window != nil else {
            finish(nil)
            return
        }
        // Beside the story, in the run's private folder, which is also deleted
        // on quit should the share never report back.
        let folder = story.deletingLastPathComponent()
            .appendingPathComponent("share-\(UUID().uuidString)", isDirectory: true)
        let file = folder.appendingPathComponent(Self.fileName)
        do {
            try FileManager.default.createDirectory(
                at: folder, withIntermediateDirectories: false,
                attributes: [.posixPermissions: 0o700])
            shared = folder
            try png.write(to: file)
        } catch {
            finish(nil)
            return
        }
        let picker = NSSharingServicePicker(items: [file])
        picker.delegate = self
        self.picker = picker
        let middle = NSRect(x: view.bounds.midX, y: view.bounds.midY, width: 1, height: 1)
        picker.show(relativeTo: middle, of: view, preferredEdge: .minY)
    }

    // MARK: - Sharing

    func sharingServicePicker(_ picker: NSSharingServicePicker,
                              didChoose service: NSSharingService?) {
        if service == nil, picker === self.picker { finish("cancelled") }
    }

    func sharingServicePicker(_ picker: NSSharingServicePicker,
                              delegateFor sharingService: NSSharingService)
        -> NSSharingServiceDelegate? {
        self
    }

    func sharingService(_ sharingService: NSSharingService, didShareItems items: [Any]) {
        if isCurrent(items) { finish("shared") }
    }

    func sharingService(_ sharingService: NSSharingService, didFailToShareItems items: [Any],
                        error: Error) {
        guard isCurrent(items) else { return }
        let cancelled = (error as NSError).code == NSUserCancelledError
        finish(cancelled ? "cancelled" : nil)
    }

    /// A late answer about an earlier picture must not end the current one.
    private func isCurrent(_ items: [Any]) -> Bool {
        guard let shared else { return false }
        let urls = items.compactMap { $0 as? URL }
        return urls.isEmpty || urls.contains { $0.path.contains(shared.lastPathComponent) }
    }
}
