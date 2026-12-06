// Checks the launch-argument and exit-code rules without launching the app.
// Compiled and run by macapp/smoke_test.py. The "home" used here is a stand-in.
import Foundation
import ImageIO

@main
struct LogicCheck {
    static var failures = 0

    static func check(_ ok: Bool, _ label: String) {
        if !ok {
            failures += 1
            print("FAIL: \(label)")
        }
    }

    /// A plain picture of one colour.
    static func picture(_ width: Int, _ height: Int, _ type: String) -> Data {
        let canvas = CGContext(
            data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
            space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
        canvas.setFillColor(red: 0.5, green: 0.1, blue: 0.6, alpha: 1)
        canvas.fill(CGRect(x: 0, y: 0, width: width, height: height))
        let data = NSMutableData()
        let destination = CGImageDestinationCreateWithData(data, type as CFString, 1, nil)!
        CGImageDestinationAddImage(destination, canvas.makeImage()!, nil)
        CGImageDestinationFinalize(destination)
        return data as Data
    }

    static func main() throws {
        let files = FileManager.default
        let root = files.temporaryDirectory.appendingPathComponent("imw-check-\(getpid())")
        let home = root.appendingPathComponent("home")
        try files.createDirectory(at: home.appendingPathComponent("Library/Messages"),
                                  withIntermediateDirectories: true)
        defer { try? files.removeItem(at: root) }
        let link = root.appendingPathComponent("link")
        try files.createSymbolicLink(at: link,
                                     withDestinationURL: home.appendingPathComponent("Library"))

        func parse(_ arguments: [String], debug: Bool) -> LaunchMode {
            LaunchOptions.parse(arguments, debugBuild: debug, home: home.path)
        }
        func refused(_ mode: LaunchMode) -> Bool {
            if case .refused = mode { return true }
            return false
        }

        // A release build runs on real data only, and never when asked to test.
        check(parse([], debug: false) == .real, "release, no arguments")
        check(parse(["-NSDocumentRevisionsDebugMode", "YES"], debug: false) == .real,
              "release, system arguments")
        for arguments in [["--db", "/tmp/a"], ["--db=/tmp/a"], ["--contacts", "/tmp/b"],
                          ["--python", "/tmp/p"], ["--smoke-test", "/tmp/s"], ["--db"]] {
            check(refused(parse(arguments, debug: false)), "release refuses \(arguments)")
        }

        // A debug build runs on synthetic data only.
        let library = home.path + "/Library"
        for arguments in [
            [], ["--db", "/tmp/a"], ["--contacts", "/tmp/b"], ["--db", "--contacts", "/tmp/b"],
            ["--db", "/tmp/a", "--contacts"], ["--db=/tmp/a", "--contacts", "/tmp/b"],
            ["--db", "/tmp/a", "--db", "/tmp/c", "--contacts", "/tmp/b"],
            ["--db", "", "--contacts", "/tmp/b"],
            ["--db", library + "/Messages/chat.db", "--contacts", "/tmp/b"],
            ["--db", "/tmp/a", "--contacts", library + "/Application Support/AddressBook"],
            ["--db", "/tmp/a", "--contacts", library],
            ["--db", library.uppercased() + "/x", "--contacts", "/tmp/b"],
            ["--db", link.path + "/Messages", "--contacts", "/tmp/b"],
            ["--db", home.path + "/x/../Library/y", "--contacts", "/tmp/b"],
        ] {
            check(refused(parse(arguments, debug: true)), "debug refuses \(arguments)")
        }
        check(parse(["--db", "/tmp/a", "-x", "y", "--contacts", "/tmp/b"], debug: true)
              == .synthetic(SyntheticInput(database: "/tmp/a", contacts: "/tmp/b",
                                           python: nil, smokeDirectory: nil)),
              "debug accepts synthetic paths")

        // Exit codes.
        let story = root.appendingPathComponent("story.html")
        try Data().write(to: story)
        let missing = root.appendingPathComponent("missing.html")
        func outcome(_ status: Int32, _ errors: String = "", _ output: URL? = nil) -> BackendOutcome {
            BackendRun.outcome(status: status, errors: errors, output: output ?? story)
        }
        check(outcome(0) == .story(story), "success")
        check(outcome(0, "", missing) == .failed("No story was produced."), "no file")
        check(outcome(10) == .noAccess, "no access")
        check(outcome(11) == .notSetUp, "not set up")
        check(outcome(1, "xcrun: error: invalid active developer path") == .missingTools,
              "broken tools")
        check(outcome(69, "You have not agreed to the Xcode license agreements.") == .missingTools,
              "license")
        check(outcome(1, "first\nCould not read the database: bad\n")
              == .failed("Could not read the database: bad"), "last line")
        check(outcome(-1) == .failed("The backend stopped (code -1)."), "killed")

        // Pictures from the story: only a PNG of the right size and not too
        // large, with a known action, is accepted.
        let good = picture(1080, 1920, "public.png")
        let text = good.base64EncodedString()
        for action in ["copy", "save", "share"] {
            check(ExportRequest.parse(["action": action, "png": text])?.png == good,
                  "export accepts \(action)")
        }
        var padded = good
        padded.append(Data(count: ExportRequest.maximumBytes))
        var corrupt = good
        corrupt.replaceSubrange(40..<(good.count - 12),
                                with: Data(count: good.count - 52))
        let bad: [(String, Any)] = [
            ("not a dictionary", text),
            ("no action", ["png": text]),
            ("no picture", ["action": "copy"]),
            ("an unknown action", ["action": "open", "png": text]),
            ("an extra field", ["action": "save", "png": text, "path": "/tmp/x"]),
            ("a number", ["action": "copy", "png": 7]),
            ("empty", ["action": "copy", "png": ""]),
            ("not base64", ["action": "copy", "png": "!" + text]),
            ("a data address", ["action": "copy", "png": "data:image/png;base64," + text]),
            ("other bytes", ["action": "copy",
                             "png": Data("hello".utf8).base64EncodedString()]),
            ("a JPEG", ["action": "copy",
                        "png": picture(1080, 1920, "public.jpeg").base64EncodedString()]),
            ("the wrong size", ["action": "copy",
                                "png": picture(1080, 1080, "public.png").base64EncodedString()]),
            ("cut short", ["action": "copy",
                           "png": good.prefix(good.count - 20).base64EncodedString()]),
            ("only a header", ["action": "copy",
                               "png": (good.prefix(33) + good.suffix(12)).base64EncodedString()]),
            ("too large", ["action": "copy", "png": padded.base64EncodedString()]),
            ("too long", ["action": "copy",
                          "png": String(repeating: "A",
                                        count: ExportRequest.maximumCharacters + 4)]),
        ]
        for (label, body) in bad {
            check(ExportRequest.parse(body) == nil, "export refuses \(label)")
        }

        print(failures == 0 ? "logic checks passed" : "\(failures) logic checks failed")
        exit(failures == 0 ? 0 : 1)
    }
}
