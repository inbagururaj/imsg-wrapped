#if DEBUG
import SwiftUI
import WebKit

/// Drives a debug build from the inside, so that no Accessibility or screen
/// recording permission is needed. Writes report.json and pictures into the
/// directory given with --smoke-test. Only reachable with synthetic data.
@MainActor
final class SmokeTest {
    private static let watchdog: TimeInterval = 40

    private let model: AppModel
    private let input: SyntheticInput
    private let directory: URL
    private var report: [String: Any] = [:]
    private var slowestKey: TimeInterval = 0

    init(model: AppModel, input: SyntheticInput, directory: String) {
        self.model = model
        self.input = input
        self.directory = URL(fileURLWithPath: directory, isDirectory: true)
    }

    func start() {
        DispatchQueue.main.asyncAfter(deadline: .now() + Self.watchdog) {
            MainActor.assumeIsolated {
                self.report["watchdog"] = true
                self.write()
                NSApp.terminate(nil)
            }
        }
        Task { await run() }
    }

    private func run() async {
        if exists("hold-loading") {
            // The test ends the app by signal while the backend is running.
            await pause(1.5)
            report["phase"] = phaseName
            noteRunDirectory()
            snapshotWindow("window.png")
            write()
            mark("ready")
            return
        }
        await settle()
        report["phase"] = phaseName
        report["backendRuns"] = model.generation
        noteRunDirectory()

        if case .story = model.phase {
            await checkStory()
        } else {
            await pause(1)
            snapshotWindow("window.png")
            if model.phase == .needsAccess {
                // The test makes the database readable, then asks for a retry.
                mark("needs-access")
                if await wait(10, until: { self.exists("retry") }) {
                    model.regenerate()
                    await settle()
                    report["afterRetry"] = phaseName
                }
            }
        }

        write()
        if exists("hold") {
            mark("ready") // the test now ends the app with a signal
        } else if exists("close-window") {
            NSApp.windows.first(where: { $0.isVisible })?.performClose(nil)
        } else {
            NSApp.terminate(nil)
        }
    }

    private func noteRunDirectory() {
        guard let url = model.runDirectory?.url else { return }
        report["runDirectory"] = url.path
        let attributes = try? FileManager.default.attributesOfItem(atPath: url.path)
        report["runDirectoryMode"] = attributes?[.posixPermissions] as? Int ?? -1
    }

    private func checkStory() async {
        guard var view = await loadedView(excluding: nil) else {
            report["loaded"] = false
            return
        }
        report["loaded"] = true
        await pause(1.5)
        if let window = view.window {
            report["aspectLocked"] = window.contentAspectRatio == NSSize(width: 9, height: 16)
            report["webViewWidth"] = Double(view.bounds.width)
            report["webViewHeight"] = Double(view.bounds.height)
            report["keyWindow"] = window.isKeyWindow
        }
        report["persistentStore"] = view.configuration.websiteDataStore.isPersistent
        report["cards"] = await number(view, "document.querySelectorAll('.card').length")
        report["focused"] = hasFocus(view)

        // Muted first, so that the test makes no noise. The first arrow key only
        // starts the story; the sound runs, silently.
        report["mutedBeforeM"] = await muted(view)
        report["mutedAfterM"] = await pressMute(view)
        report["cardAfterStart"] = await start(view)
        await pause(1)
        let early = await seconds(view)
        await pause(0.5)
        report["audioElapsed"] = await seconds(view) - early
        report["audioState"] = await evaluate(view, "window.story.audio().context") as? String ?? "?"
        report["audioMuted"] = await evaluate(view, "window.story.audio().muted") as? Bool ?? false
        report["audioFailure"] = await evaluate(view, "window.story.audio().failure") as? String ?? ""

        // Arrow keys, with nothing ever clicked.
        report["cardAtStart"] = await activeCard(view)
        report["cardAfterRight"] = await arrow(view, right: true, expecting: "card-total")
        report["cardAfterLeft"] = await arrow(view, right: false, expecting: "card-intro")
        _ = await arrow(view, right: true, expecting: "card-total")
        await pause(2.5)
        await snapshot(view, "story.png")
        await checkSharing(view)

        // Leaving the story must be impossible. ".invalid" never resolves.
        let refusedBefore = StoryWebView.Coordinator.latest?.coordinator.refused ?? 0
        _ = await evaluate(view, "location.href = 'https://example.invalid/a'; true")
        await pause(0.5)
        _ = await evaluate(view, """
            (function () { var a = document.createElement('a'); a.href = 'https://example.invalid/b';
              document.body.appendChild(a); a.click(); a.remove(); return true; })()
            """)
        await pause(0.5)
        report["windowOpenBlocked"] = await evaluate(
            view, "window.open('https://example.invalid/c') === null") as? Bool ?? false
        await pause(0.5)
        report["refusedNavigations"] =
            (StoryWebView.Coordinator.latest?.coordinator.refused ?? 0) - refusedBefore
        report["stillOnStory"] = view.url?.isFileURL == true
        report["cardsAfterNavigation"] = await number(view, "document.querySelectorAll('.card').length")

        // Cmd+R, through the menu.
        let generation = model.generation
        press(view, code: 15, characters: "r", flags: [.command])
        let restarted = await wait(5, until: { self.model.generation == generation + 1 })
        report["commandR"] = restarted
        guard restarted else { return }
        await settle()
        report["phaseAfterRegenerate"] = phaseName
        guard let fresh = await loadedView(excluding: view) else {
            report["reloaded"] = false
            return
        }
        view = fresh
        report["reloaded"] = true
        await pause(1.5)
        report["focusedAfterRegenerate"] = hasFocus(view)
        report["appActive"] = NSApp.isActive
        report["mutedAfterRegenerateM"] = await pressMute(view)
        _ = await start(view)
        report["cardAfterRegenerateRight"] = await arrow(view, right: true, expecting: "card-total")
        if let url = model.runDirectory?.url {
            let names = (try? FileManager.default.contentsOfDirectory(atPath: url.path)) ?? []
            report["storyFiles"] = names.filter { $0.hasSuffix(".html") }
        }
    }

    /// The picture handler, through the page: bad requests are refused, and a
    /// copy arrives. Only a private pasteboard is used, and no panel is opened.
    private func checkSharing(_ view: WKWebView) async {
        guard let export = StoryWebView.Coordinator.latest?.coordinator.export else { return }
        let board = NSPasteboard(name: NSPasteboard.Name("com.inbagururaj.imessagewrapped.smoke"))
        defer { board.releaseGlobally() }
        board.clearContents()
        export.pasteboard = board
        report["shareActions"] = await evaluate(view, """
            Array.from(document.querySelectorAll('#menu [data-action]'),
              function (b) { return b.getAttribute('data-action'); }).join()
            """) as? String ?? "?"
        // Each must be rejected. "save" and "share" must be, too, before any
        // panel or menu could open.
        let accepted = await call(view, """
            const good = window.story.image(0, false).split(',')[1];
            const bad = {
              text: good, nothing: {}, action: {action: 'open', png: good},
              extra: {action: 'copy', png: good, path: 'x'},
              base64: {action: 'copy', png: '!!!!'},
              bytes: {action: 'save', png: btoa('not a picture at all')},
              small: {action: 'share', png: document.createElement('canvas')
                .toDataURL('image/png').split(',')[1]},
              short: {action: 'copy', png: good.slice(0, 400)}
            };
            const accepted = [];
            for (const name in bad) {
              try {
                await window.webkit.messageHandlers.imageExport.postMessage(bad[name]);
                accepted.push(name);
              } catch (error) {}
            }
            return accepted;
            """)
        report["badPictures"] = accepted as? [String] ?? ["no answer"]
        report["refusedLeftPasteboard"] = board.data(forType: .png) == nil

        let card = await activeCard(view)
        _ = await evaluate(view, "document.getElementById('share').click(); true")
        report["copyPaused"] = await evaluate(
            view, "document.getElementById('stage').classList.contains('paused')") as? Bool ?? false
        _ = await evaluate(view, "document.querySelector('#menu [data-action=copy]').click(); true")
        let status = "document.querySelector('#menu .status').textContent"
        let began = Date()
        var said = await evaluate(view, status) as? String ?? ""
        while said != "Copied." && Date().timeIntervalSince(began) < 3 {
            await pause(0.1)
            said = await evaluate(view, status) as? String ?? ""
        }
        report["copyStatus"] = said
        if let data = board.data(forType: .png), let bitmap = NSBitmapImageRep(data: data) {
            report["copiedSize"] = "\(bitmap.pixelsWide)x\(bitmap.pixelsHigh)"
            try? data.write(to: directory.appendingPathComponent("copied.png"))
        }
        _ = await evaluate(view, "document.querySelector('#menu .close').click(); true")
        report["copyKeptCard"] = await activeCard(view) == card
    }

    // MARK: - Helpers

    /// Runs script as the body of an asynchronous function.
    private func call(_ view: WKWebView, _ script: String) async -> Any? {
        await withCheckedContinuation { continuation in
            view.callAsyncJavaScript(script, arguments: [:], in: nil, in: .page) { result in
                continuation.resume(returning: try? result.get())
            }
        }
    }

    private var phaseName: String {
        switch model.phase {
        case .loading: return "loading"
        case .story: return "story"
        case .needsAccess: return "needsAccess"
        case .notSetUp: return "notSetUp"
        case .missingTools: return "missingTools"
        case .failed: return "failed"
        case .refused: return "refused"
        }
    }

    private func settle() async {
        _ = await wait(20, until: { self.model.phase != .loading })
    }

    private func pause(_ seconds: Double) async {
        try? await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000))
    }

    private func wait(_ seconds: Double, until done: () -> Bool) async -> Bool {
        let deadline = Date().addingTimeInterval(seconds)
        while !done() {
            if Date() > deadline { return false }
            await pause(0.1)
        }
        return true
    }

    private func loadedView(excluding old: WKWebView?) async -> FocusingWebView? {
        let found = await wait(10, until: {
            guard let latest = StoryWebView.Coordinator.latest else { return false }
            return latest.view !== old && latest.coordinator.loaded && latest.view.window != nil
        })
        return found ? StoryWebView.Coordinator.latest?.view : nil
    }

    private func hasFocus(_ view: NSView) -> Bool {
        guard let responder = view.window?.firstResponder as? NSView else { return false }
        return responder === view || responder.isDescendant(of: view)
    }

    private func press(_ view: NSView, code: UInt16, characters: String,
                       flags: NSEvent.ModifierFlags) {
        guard let window = view.window else { return }
        for type in [NSEvent.EventType.keyDown, .keyUp] {
            if let event = NSEvent.keyEvent(
                with: type, location: .zero, modifierFlags: flags,
                timestamp: ProcessInfo.processInfo.systemUptime,
                windowNumber: window.windowNumber, context: nil, characters: characters,
                charactersIgnoringModifiers: characters, isARepeat: false, keyCode: code) {
                NSApp.sendEvent(event)
            }
        }
    }

    /// Press an arrow key once, then give the page a few seconds to react: a
    /// window in the background may be slow to handle it.
    private func arrow(_ view: NSView, right: Bool, expecting card: String) async -> String {
        guard let web = view as? WKWebView else { return "?" }
        press(view, code: right ? 124 : 123, characters: right ? "\u{F703}" : "\u{F702}",
              flags: [.numericPad, .function])
        let began = Date()
        var shown = await activeCard(web)
        while shown != card && Date().timeIntervalSince(began) < 3 {
            await pause(0.1)
            shown = await activeCard(web)
        }
        slowestKey = max(slowestKey, Date().timeIntervalSince(began))
        report["slowestKeySeconds"] = (slowestKey * 100).rounded() / 100
        return shown
    }

    /// Gets past "Tap to start" with an arrow key, and says which card is shown.
    private func start(_ view: WKWebView) async -> String {
        press(view, code: 124, characters: "\u{F703}", flags: [.numericPad, .function])
        let began = Date()
        while await evaluate(view, "document.getElementById('start').hidden") as? Bool != true,
              Date().timeIntervalSince(began) < 3 {
            await pause(0.1)
        }
        return await activeCard(view)
    }

    private func muted(_ view: WKWebView) async -> Bool {
        await evaluate(view, "window.story.audio().muted") as? Bool ?? false
    }

    /// Presses M, and says at once whether the story took it, before any other
    /// key could.
    private func pressMute(_ view: WKWebView) async -> Bool {
        press(view, code: 46, characters: "m", flags: [])
        let began = Date()
        var now = await muted(view)
        while !now && Date().timeIntervalSince(began) < 3 {
            await pause(0.1)
            now = await muted(view)
        }
        return now
    }

    private func seconds(_ view: WKWebView) async -> Double {
        await evaluate(view, "window.story.audio().time") as? Double ?? -1
    }

    private func evaluate(_ view: WKWebView, _ script: String) async -> Any? {
        await withCheckedContinuation { continuation in
            view.evaluateJavaScript(script) { value, _ in continuation.resume(returning: value) }
        }
    }

    private func number(_ view: WKWebView, _ script: String) async -> Int {
        await evaluate(view, script) as? Int ?? -1
    }

    private func activeCard(_ view: WKWebView) async -> String {
        await evaluate(view, "document.querySelector('.card.active').id") as? String ?? "?"
    }

    private func snapshot(_ view: WKWebView, _ name: String) async {
        let image: NSImage? = await withCheckedContinuation { continuation in
            view.takeSnapshot(with: nil) { image, _ in continuation.resume(returning: image) }
        }
        if let data = image?.tiffRepresentation, let bitmap = NSBitmapImageRep(data: data) {
            save(bitmap, name)
        }
    }

    private func snapshotWindow(_ name: String) {
        guard let view = NSApp.windows.first(where: { $0.isVisible })?.contentView,
              let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { return }
        view.cacheDisplay(in: view.bounds, to: bitmap)
        save(bitmap, name)
    }

    private func save(_ bitmap: NSBitmapImageRep, _ name: String) {
        let data = bitmap.representation(using: .png, properties: [:])
        try? data?.write(to: directory.appendingPathComponent(name))
    }

    private func exists(_ name: String) -> Bool {
        FileManager.default.fileExists(atPath: directory.appendingPathComponent(name).path)
    }

    private func mark(_ name: String) {
        try? Data().write(to: directory.appendingPathComponent(name))
    }

    private func write() {
        if let data = try? JSONSerialization.data(
            withJSONObject: report, options: [.prettyPrinted, .sortedKeys]) {
            try? data.write(to: directory.appendingPathComponent("report.json"),
                            options: .atomic)
        }
    }
}
#endif
