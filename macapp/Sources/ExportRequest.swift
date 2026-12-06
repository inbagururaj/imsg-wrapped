import Foundation
import ImageIO

/// What the story may ask the app to do with a picture of a card. Anything but
/// exactly this is refused: an action and a 1080 x 1920 PNG of limited size.
struct ExportRequest: Equatable {
    enum Action: String {
        case copy, save, share
    }

    static let width = 1080
    static let height = 1920
    static let maximumBytes = 12 * 1024 * 1024
    /// The longest base64 text that can hold that many bytes.
    static let maximumCharacters = (maximumBytes + 2) / 3 * 4

    let action: Action
    let png: Data

    /// The body of a script message, or nil if it is not a request.
    static func parse(_ body: Any) -> ExportRequest? {
        guard let fields = body as? [String: Any], fields.count == 2,
              let name = fields["action"] as? String,
              let action = Action(rawValue: name),
              let text = fields["png"] as? String,
              text.utf8.count <= maximumCharacters,
              let png = Data(base64Encoded: text), isPicture(png) else { return nil }
        return ExportRequest(action: action, png: png)
    }

    static func isPicture(_ data: Data) -> Bool {
        let signature: [UInt8] = [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]
        let header: [UInt8] = [0, 0, 0, 13] + Array("IHDR".utf8)
        let ending: [UInt8] = [0, 0, 0, 0] + Array("IEND".utf8) + [0xAE, 0x42, 0x60, 0x82]
        // Signature, the header chunk and the end chunk at the very least.
        guard data.count >= 8 + 25 + 12, data.count <= maximumBytes else { return false }
        let start = [UInt8](data.prefix(24))
        func number(at offset: Int) -> Int {
            start[offset..<offset + 4].reduce(0) { $0 << 8 | Int($1) }
        }
        guard Array(start[0..<8]) == signature, Array(start[8..<16]) == header,
              number(at: 16) == width, number(at: 20) == height,
              [UInt8](data.suffix(12)) == ending else { return false }
        // And it must really decode.
        guard let source = CGImageSourceCreateWithData(data as CFData, nil),
              CGImageSourceGetType(source) as String? == "public.png",
              let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else { return false }
        return image.width == width && image.height == height
    }
}
