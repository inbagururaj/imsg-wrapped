import SwiftUI
import WebKit

/// Takes the keyboard as soon as it is on screen, so that the arrow keys work
/// without a click first.
final class FocusingWebView: WKWebView {
    private var observer: NSObjectProtocol?

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        if let observer { NotificationCenter.default.removeObserver(observer) }
        observer = nil
        guard let window else { return }
        observer = NotificationCenter.default.addObserver(
            forName: NSWindow.didBecomeKeyNotification, object: window, queue: .main
        ) { [weak self] _ in
            MainActor.assumeIsolated { self?.takeFocus() }
        }
        takeFocus()
    }

    func takeFocus() {
        DispatchQueue.main.async { [weak self] in
            guard let self, let window = self.window else { return }
            window.makeFirstResponder(self)
        }
    }

    deinit {
        if let observer { NotificationCenter.default.removeObserver(observer) }
    }
}

/// Shows one story file, and nothing else: every other navigation is refused.
struct StoryWebView: NSViewRepresentable {
    let story: URL

    func makeCoordinator() -> Coordinator {
        Coordinator(story: story)
    }

    func makeNSView(context: Context) -> FocusingWebView {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        configuration.preferences.javaScriptCanOpenWindowsAutomatically = false
        // The story's soundtrack is synthesized in the page; let it play.
        configuration.mediaTypesRequiringUserActionForPlayback = []
        // The story's only way out of the page: pictures of its cards.
        configuration.userContentController.addScriptMessageHandler(
            context.coordinator.export, contentWorld: .page, name: ImageExport.name)
        let view = FocusingWebView(frame: .zero, configuration: configuration)
        view.navigationDelegate = context.coordinator
        view.uiDelegate = context.coordinator
        view.allowsLinkPreview = false
        view.underPageBackgroundColor = .black
        view.unregisterDraggedTypes()
        view.loadFileURL(story, allowingReadAccessTo: story)
        #if DEBUG
        Coordinator.latest = (view, context.coordinator)
        #endif
        return view
    }

    func updateNSView(_ view: FocusingWebView, context: Context) {}

    static func dismantleNSView(_ view: FocusingWebView, coordinator: Coordinator) {
        view.configuration.userContentController.removeAllScriptMessageHandlers()
        coordinator.export.finish("cancelled")
    }

    final class Coordinator: NSObject, WKNavigationDelegate, WKUIDelegate {
        #if DEBUG
        static var latest: (view: FocusingWebView, coordinator: Coordinator)?
        var refused = 0
        var loaded = false
        #endif

        let export: ImageExport
        private let story: URL

        init(story: URL) {
            self.story = story
            export = ImageExport(story: story)
        }

        private func isStory(_ url: URL?) -> Bool {
            guard let url, url.isFileURL else { return false }
            return url.resolvingSymlinksInPath().path == story.resolvingSymlinksInPath().path
        }

        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                     decisionHandler: @escaping @MainActor @Sendable (WKNavigationActionPolicy) -> Void) {
            if isStory(action.request.url) {
                decisionHandler(.allow)
            } else {
                #if DEBUG
                refused += 1
                #endif
                decisionHandler(.cancel)
            }
        }

        func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                     for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
            nil
        }

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            (webView as? FocusingWebView)?.takeFocus()
            #if DEBUG
            loaded = true
            #endif
        }

        func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
            webView.loadFileURL(story, allowingReadAccessTo: story)
        }
    }
}
