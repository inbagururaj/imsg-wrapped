import SwiftUI

#if DEBUG
private let isDebugBuild = true
#else
private let isDebugBuild = false
#endif

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate {
    let model = AppModel(mode: LaunchOptions.parse(
        Array(CommandLine.arguments.dropFirst()), debugBuild: isDebugBuild))
    private var signals: [DispatchSourceSignal] = []
    #if DEBUG
    private var smokeTest: SmokeTest?
    #endif

    func applicationDidFinishLaunching(_ notification: Notification) {
        // Quit properly, deleting the run directory, when asked to by signal.
        for number in [SIGTERM, SIGINT, SIGHUP] {
            signal(number, SIG_IGN)
            let source = DispatchSource.makeSignalSource(signal: number, queue: .main)
            source.setEventHandler { NSApp.terminate(nil) }
            source.resume()
            signals.append(source)
        }
        ProcessInfo.processInfo.disableSuddenTermination()
        NSApp.activate(ignoringOtherApps: true)
        model.start()
        #if DEBUG
        if case .synthetic(let input) = model.mode, let directory = input.smokeDirectory {
            smokeTest = SmokeTest(model: model, input: input, directory: directory)
            smokeTest?.start()
        }
        #endif
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }

    func applicationWillTerminate(_ notification: Notification) {
        model.shutDown()
    }
}

/// A portrait window that keeps the story's 9:16 shape while resizing.
struct PortraitWindow: NSViewRepresentable {
    static let minimum = NSSize(width: 270, height: 480)

    func makeNSView(context: Context) -> NSView { Shaper() }

    func updateNSView(_ view: NSView, context: Context) {}

    private final class Shaper: NSView {
        private var shaped = false

        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            guard !shaped, window != nil else { return }
            shaped = true
            // After SwiftUI has finished placing the window.
            DispatchQueue.main.async { [weak self] in
                guard let window = self?.window else { return }
                window.isRestorable = false
                window.tabbingMode = .disallowed
                window.backgroundColor = .black
                // Otherwise the title bar covers the top of the 9:16 area.
                window.styleMask.remove(.fullSizeContentView)
                window.contentAspectRatio = NSSize(width: 9, height: 16)
                window.contentMinSize = PortraitWindow.minimum
                let room = (window.screen ?? NSScreen.main)?.visibleFrame.height ?? 860
                let height = max(PortraitWindow.minimum.height, min(800, room - 60))
                window.setContentSize(NSSize(width: (height * 9 / 16).rounded(), height: height))
                window.center()
            }
        }
    }
}

struct RegenerateCommand: Commands {
    @ObservedObject var model: AppModel

    var body: some Commands {
        CommandGroup(replacing: .newItem) {
            Button("Regenerate", action: model.regenerate)
                .keyboardShortcut("r", modifiers: .command)
        }
    }
}

@main
struct IMessageWrappedApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate

    init() {
        // Paths given as test arguments are not documents to open.
        UserDefaults.standard.register(defaults: ["NSTreatUnknownArgumentsAsOpen": "NO"])
    }

    var body: some Scene {
        Window("iMessage Wrapped", id: "story") {
            RootView(model: delegate.model)
                .frame(minWidth: PortraitWindow.minimum.width, maxWidth: .infinity,
                       minHeight: PortraitWindow.minimum.height, maxHeight: .infinity)
                .background(PortraitWindow())
        }
        .defaultSize(width: 450, height: 800)
        .windowResizability(.contentMinSize)
        .commands { RegenerateCommand(model: delegate.model) }
    }
}
