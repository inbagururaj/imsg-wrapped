import Foundation

enum Phase: Equatable {
    case loading
    case story(URL)
    case needsAccess
    case notSetUp
    case missingTools
    case failed(String)
    case refused(String)
}

/// Owns the run directory and the backend, and says what the window shows.
@MainActor
final class AppModel: ObservableObject {
    @Published private(set) var phase = Phase.loading
    /// Counts backend runs; each story gets its own file and web view.
    private(set) var generation = 0

    let mode: LaunchMode
    private(set) var runDirectory: RunDirectory?
    private var running: BackendRun?
    private var isShutDown = false

    init(mode: LaunchMode) {
        self.mode = mode
    }

    var canRegenerate: Bool {
        if case .refused = mode { return false }
        return running == nil && !isShutDown
    }

    func start() {
        if case .refused(let reason) = mode {
            phase = .refused(reason)
            return
        }
        RunDirectory.removeStale()
        regenerate()
    }

    func regenerate() {
        guard canRegenerate else { return }
        let synthetic: SyntheticInput?
        if case .synthetic(let input) = mode {
            synthetic = input
        } else {
            synthetic = nil
        }
        guard let script = Bundle.main.url(forResource: "wrapped", withExtension: "py") else {
            phase = .failed("The app is incomplete: wrapped.py is missing. Build it again.")
            return
        }
        let directory: RunDirectory
        do {
            directory = try runDirectory ?? RunDirectory()
        } catch {
            phase = .failed("Could not create a temporary folder: \(error.localizedDescription)")
            return
        }
        runDirectory = directory
        generation += 1
        let output = directory.url.appendingPathComponent("story-\(generation).html")
        let run = BackendRun(BackendRequest(
            script: script, output: output,
            temporaryDirectory: directory.temporary,
            // With synthetic data, "~" is an empty folder, not your home.
            home: synthetic == nil ? NSHomeDirectory() : directory.temporary.path,
            python: synthetic?.python ?? BackendRun.systemPython,
            synthetic: synthetic))
        running = run
        phase = .loading
        DispatchQueue.global(qos: .userInitiated).async {
            let outcome = run.run()
            DispatchQueue.main.async {
                MainActor.assumeIsolated { self.finished(outcome) }
            }
        }
    }

    func shutDown() {
        isShutDown = true
        running?.cancel()
        running = nil
        runDirectory?.remove()
        runDirectory = nil
    }

    private func finished(_ outcome: BackendOutcome) {
        guard !isShutDown else { return }
        running = nil
        switch outcome {
        case .story(let url):
            removeStories(except: url)
            phase = .story(url)
        case .noAccess:
            phase = .needsAccess
        case .notSetUp:
            phase = .notSetUp
        case .missingTools:
            phase = .missingTools
        case .failed(let message):
            phase = .failed(message)
        }
    }

    private func removeStories(except keep: URL) {
        guard let directory = runDirectory?.url,
              let names = try? FileManager.default.contentsOfDirectory(atPath: directory.path)
        else { return }
        for name in names where name.hasSuffix(".html") && name != keep.lastPathComponent {
            try? FileManager.default.removeItem(at: directory.appendingPathComponent(name))
        }
    }
}
