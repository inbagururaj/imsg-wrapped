import SwiftUI

let fullDiskAccessSettings = URL(
    string: "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles")!

struct RootView: View {
    @ObservedObject var model: AppModel

    var body: some View {
        ZStack {
            Color.black
            content
        }
        .preferredColorScheme(.dark)
    }

    @ViewBuilder private var content: some View {
        switch model.phase {
        case .loading:
            LoadingView()
        case .story(let url):
            StoryWebView(story: url).id(url)
        case .needsAccess:
            NeedsAccessView(retry: model.regenerate)
        case .notSetUp:
            MessageScreen(
                symbol: "message", title: "Messages isn't set up",
                message: "Open Messages on this Mac, sign in and let your conversations "
                    + "sync. Then try again.",
                retry: model.regenerate)
        case .missingTools:
            MissingToolsView(retry: model.regenerate)
        case .failed(let message):
            MessageScreen(
                symbol: "exclamationmark.triangle", title: "Something went wrong",
                message: message, retry: model.regenerate)
        case .refused(let reason):
            MessageScreen(
                symbol: "hand.raised", title: "Nothing was read",
                message: reason, retry: nil)
        }
    }
}

struct LoadingView: View {
    var body: some View {
        Screen {
            ProgressView().controlSize(.large)
            Text("Wrapping your year…").font(.title2.bold())
            Text("Working from a temporary copy on this Mac. Nothing is sent anywhere.")
                .foregroundStyle(.secondary)
        }
    }
}

struct NeedsAccessView: View {
    let retry: () -> Void

    var body: some View {
        Screen {
            Symbol(name: "lock.shield")
            Text("Full Disk Access needed").font(.title2.bold())
            Text("macOS protects your messages. To read them, switch on iMessage Wrapped in "
                 + "System Settings > Privacy & Security > Full Disk Access. "
                 + "If it isn't listed, add it with the + button.")
            Text("Then press Try Again. If that still fails, quit iMessage Wrapped "
                 + "and open it again.")
                .foregroundStyle(.secondary)
            Button("Open Settings") { NSWorkspace.shared.open(fullDiskAccessSettings) }
                .buttonStyle(.borderedProminent)
            Button("Try Again", action: retry)
        }
    }
}

struct MissingToolsView: View {
    let retry: () -> Void
    private let command = "xcode-select --install"

    var body: some View {
        Screen {
            Symbol(name: "wrench.and.screwdriver")
            Text("Command Line Tools needed").font(.title2.bold())
            Text("iMessage Wrapped needs Python, which comes with Apple's free Command "
                 + "Line Developer Tools. To install them:")
            VStack(alignment: .leading, spacing: 8) {
                Step(1, "Open Terminal: press Command-Space, type Terminal, "
                     + "then press Return.")
                Step(2, "Press Copy Command below. In Terminal, press Command-V, "
                     + "then Return.")
                Step(3, "In the window that appears, click Install and agree to "
                     + "the license.")
                Step(4, "Wait for it to finish. It needs the internet and can take "
                     + "a while.")
                Step(5, "Come back here and press Try Again.")
            }
            Text(command)
                .font(.system(.body, design: .monospaced))
                .textSelection(.enabled)
                .padding(8)
                .background(.quaternary, in: RoundedRectangle(cornerRadius: 6))
            Button("Copy Command") {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString(command, forType: .string)
            }
            Button("Try Again", action: retry).buttonStyle(.borderedProminent)
            Text("Have Xcode? Open it once and accept its license, then press "
                 + "Try Again.")
                .foregroundStyle(.secondary)
        }
    }
}

private struct Step: View {
    let number: Int
    let text: String

    init(_ number: Int, _ text: String) {
        self.number = number
        self.text = text
    }

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 8) {
            Text("\(number).").monospacedDigit()
            Text(text).multilineTextAlignment(.leading)
        }
    }
}

struct MessageScreen: View {
    let symbol: String
    let title: String
    let message: String
    let retry: (() -> Void)?

    var body: some View {
        Screen {
            Symbol(name: symbol)
            Text(title).font(.title2.bold())
            Text(message).textSelection(.enabled)
            if let retry {
                Button("Try Again", action: retry).buttonStyle(.borderedProminent)
            }
        }
    }
}

private struct Symbol: View {
    let name: String

    var body: some View {
        Image(systemName: name).font(.system(size: 40)).foregroundStyle(.pink)
    }
}

/// Centred, and scrollable when the window is at its smallest.
private struct Screen<Content: View>: View {
    @ViewBuilder let content: Content

    var body: some View {
        GeometryReader { space in
            ScrollView {
                VStack(spacing: 14) { content }
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(24)
                    .frame(maxWidth: .infinity, minHeight: space.size.height)
            }
        }
        .foregroundStyle(.white)
    }
}
