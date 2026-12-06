import Foundation

/// Exit codes of `wrapped.py --non-interactive`.
enum BackendExit {
    static let success: Int32 = 0
    static let noAccess: Int32 = 10
    static let notSetUp: Int32 = 11
}

enum BackendOutcome: Equatable {
    case story(URL)
    case noAccess
    case notSetUp
    case missingTools
    case failed(String)
}

struct BackendRequest {
    let script: URL
    let output: URL
    let temporaryDirectory: URL
    let home: String
    let python: String
    let synthetic: SyntheticInput?
}

/// One run of the bundled Python backend. `run()` blocks, so call it off the
/// main thread. Its standard output is discarded and nothing is logged: it
/// deals in other people's names.
final class BackendRun: @unchecked Sendable {
    static let systemPython = "/usr/bin/python3"

    private let request: BackendRequest
    private let process = Process()
    private let lock = NSLock()
    private var cancelled = false
    private var started = false

    init(_ request: BackendRequest) {
        self.request = request
    }

    func run() -> BackendOutcome {
        guard FileManager.default.isExecutableFile(atPath: request.python) else {
            return .missingTools
        }
        // Without the developer tools, running the system python3 only opens
        // an installer prompt; asking xcode-select does not.
        if request.python == Self.systemPython && !Self.developerToolsPresent() {
            return .missingTools
        }

        var arguments = ["-s", "-B", request.script.path, "--non-interactive",
                         "--out", request.output.path]
        if let input = request.synthetic {
            arguments += ["--db", input.database, "--contacts", input.contacts]
        }
        process.executableURL = URL(fileURLWithPath: request.python)
        process.arguments = arguments
        // A fresh environment: nothing inherited can redirect Python. TMPDIR
        // keeps the temporary database copies inside this run's directory.
        process.environment = [
            "PATH": "/usr/bin:/bin",
            "HOME": request.home,
            "TMPDIR": request.temporaryDirectory.path + "/",
            "LANG": "en_US.UTF-8",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1",
        ]
        process.currentDirectoryURL = request.temporaryDirectory
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = FileHandle.nullDevice
        let errors = Pipe()
        process.standardError = errors

        lock.lock()
        if cancelled {
            lock.unlock()
            return .failed("Cancelled.")
        }
        do {
            try process.run()
            started = true
            lock.unlock()
        } catch {
            lock.unlock()
            return .failed("Could not start Python: \(error.localizedDescription)")
        }

        let data = errors.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        let status = process.terminationReason == .exit ? process.terminationStatus : -1
        return Self.outcome(
            status: status, errors: String(decoding: data.suffix(4096), as: UTF8.self),
            output: request.output)
    }

    /// Stop the process, forcibly if it does not stop promptly.
    func cancel() {
        lock.lock()
        defer { lock.unlock() }
        cancelled = true
        guard started, process.isRunning else { return }
        process.terminate()
        let deadline = Date().addingTimeInterval(2)
        while process.isRunning && Date() < deadline {
            usleep(20_000)
        }
        if process.isRunning {
            kill(process.processIdentifier, SIGKILL)
            usleep(100_000)
        }
    }

    static func outcome(status: Int32, errors: String, output: URL) -> BackendOutcome {
        switch status {
        case BackendExit.success:
            return FileManager.default.fileExists(atPath: output.path)
                ? .story(output) : .failed("No story was produced.")
        case BackendExit.noAccess:
            return .noAccess
        case BackendExit.notSetUp:
            return .notSetUp
        default:
            // What the /usr/bin/python3 stub says when it cannot find Python.
            let markers = ["xcode-select:", "xcrun: error", "Xcode license",
                           "invalid active developer path"]
            if markers.contains(where: errors.contains) {
                return .missingTools
            }
            let last = errors.split(whereSeparator: \.isNewline).last.map(String.init)
            return .failed(String((last ?? "The backend stopped (code \(status)).").prefix(300)))
        }
    }

    private static func developerToolsPresent() -> Bool {
        let check = Process()
        check.executableURL = URL(fileURLWithPath: "/usr/bin/xcode-select")
        check.arguments = ["-p"]
        check.standardOutput = FileHandle.nullDevice
        check.standardError = FileHandle.nullDevice
        do {
            try check.run()
        } catch {
            return false
        }
        check.waitUntilExit()
        return check.terminationStatus == 0
    }
}
