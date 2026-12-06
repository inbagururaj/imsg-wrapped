import Foundation

/// A private (owner-only) temporary directory for one run of the app. It holds
/// the story and the backend's temporary database copies, and is deleted on
/// quit. One left behind by a crash is deleted at the next launch.
struct RunDirectory {
    static let prefix = "com.inbagururaj.imessagewrapped.run."

    let url: URL

    var temporary: URL { url.appendingPathComponent("tmp", isDirectory: true) }

    static var parent: URL { FileManager.default.temporaryDirectory }

    init() throws {
        let name = "\(Self.prefix)\(getpid()).XXXXXX"
        var template = Array(Self.parent.appendingPathComponent(name).path.utf8CString)
        let made: String? = template.withUnsafeMutableBufferPointer { buffer in
            guard let base = buffer.baseAddress, mkdtemp(base) != nil else { return nil }
            return String(cString: base)
        }
        guard let path = made else {
            throw POSIXError(POSIXErrorCode(rawValue: errno) ?? .EIO)
        }
        url = URL(fileURLWithPath: path, isDirectory: true)
        try FileManager.default.createDirectory(
            at: temporary, withIntermediateDirectories: false,
            attributes: [.posixPermissions: 0o700])
    }

    func remove() {
        try? FileManager.default.removeItem(at: url)
    }

    /// Delete the directories of runs whose process no longer exists.
    static func removeStale() {
        let files = FileManager.default
        guard let names = try? files.contentsOfDirectory(atPath: parent.path) else { return }
        for name in names where name.hasPrefix(prefix) {
            guard let owner = pid_t(name.dropFirst(prefix.count).prefix { $0 != "." }),
                  owner > 0, kill(owner, 0) != 0, errno == ESRCH else { continue }
            try? files.removeItem(at: parent.appendingPathComponent(name))
        }
    }
}
