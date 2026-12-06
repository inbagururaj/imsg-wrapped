import Foundation

/// Synthetic inputs for testing. Only a debug build accepts them.
struct SyntheticInput: Equatable {
    let database: String
    let contacts: String
    /// Another interpreter, to exercise the missing-Python screen.
    let python: String?
    /// Run the built-in smoke test, writing its results here.
    let smokeDirectory: String?
}

enum LaunchMode: Equatable {
    case real
    case synthetic(SyntheticInput)
    /// Nothing at all is run.
    case refused(String)
}

enum LaunchOptions {
    static let flags = ["--db", "--contacts", "--python", "--smoke-test"]

    /// Decides what a launch may read. When in doubt it refuses: arguments that
    /// ask for synthetic data must never end in real data being read, and a
    /// debug build never reads real data at all.
    static func parse(_ arguments: [String], debugBuild: Bool,
                      home: String = NSHomeDirectory()) -> LaunchMode {
        func isOurs(_ argument: String) -> Bool {
            flags.contains { argument == $0 || argument.hasPrefix($0 + "=") }
        }

        if !debugBuild {
            return arguments.contains(where: isOurs)
                ? .refused("Only a debug build accepts test arguments.")
                : .real
        }

        var values: [String: String] = [:]
        var index = 0
        while index < arguments.count {
            let argument = arguments[index]
            index += 1
            guard isOurs(argument) else { continue }
            guard flags.contains(argument), values[argument] == nil,
                  index < arguments.count, !arguments[index].isEmpty,
                  !arguments[index].hasPrefix("--") else {
                return .refused("Give \(argument) once, followed by a path.")
            }
            values[argument] = arguments[index]
            index += 1
        }

        guard let database = values["--db"], let contacts = values["--contacts"] else {
            return .refused("This debug build only runs on synthetic data: "
                            + "pass --db PATH and --contacts PATH.")
        }
        let library = resolved(home + "/Library")
        for path in [database, contacts] {
            let target = resolved(path)
            // The default macOS volume ignores case.
            if (target.lowercased() + "/").hasPrefix(library.lowercased() + "/") {
                return .refused("Test paths may not be inside your Library folder.")
            }
        }
        return .synthetic(SyntheticInput(
            database: absolute(database), contacts: absolute(contacts),
            python: values["--python"], smokeDirectory: values["--smoke-test"]))
    }

    private static func absolute(_ path: String) -> String {
        URL(fileURLWithPath: path).standardizedFileURL.path
    }

    private static func resolved(_ path: String) -> String {
        URL(fileURLWithPath: path).standardizedFileURL.resolvingSymlinksInPath().path
    }
}
