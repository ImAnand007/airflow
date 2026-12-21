import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import SwiftUI

/// ImageRenderer has no window behind its material to blur, so every plate uses the neutral desk.
@main @MainActor struct Gallery {
    enum RenderError: Error { case font, image(String), event }
    static let directory = URL(filePath: #filePath).deletingLastPathComponent()
        .appending(path: "../../build/snapshots").standardizedFileURL
    static let strings = Strings(language: "es")
    /// Renders only the plates whose name starts with the first argument, or all of them.
    static let wanted = CommandLine.arguments.dropFirst().first { !$0.hasPrefix("--") }
    /// `--live` draws each plate through the real controls in a window that is never shown.
    static let live = CommandLine.arguments.contains("--live")

    static func main() throws {
        guard Design.registerFont() else { throw RenderError.font }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        for size in [22, 28, 72, 96] { try render(Logo(CGFloat(size)), "cloud-\(size)", padding: 0) }
        try bubbles()
        try welcome()
        try panels()
        try onscreen()
        try settings()
    }

    static func render(_ view: some View, _ name: String, padding: CGFloat = 60) throws {
        if let wanted, !name.hasPrefix(wanted) { return }
        if live { return try renderLive(view, name, padding: padding) }

        let plate = view.padding(padding).background(Design.desk)
            .environment(\.snapshot, true).environment(\.colorScheme, .light)
        let renderer = ImageRenderer(content: plate)
        renderer.scale = 2
        guard let image = renderer.cgImage,
              let png = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:]) else {
            throw RenderError.image(name)
        }
        try png.write(to: directory.appending(path: name + ".png"), options: .atomic)
        print(name + ".png")
    }

    static func sample() throws -> Guide {
        let guide = Guide(setup: Setup(source: .development, root: directory), strings: strings)
        let ready = #"{"v":1,"type":"ready","core_version":"1","settings":{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"claude","background":false,"show_targets":true,"look":false,"private_apps":["com.tinyspeck.slackmacgap"],"private_sites":["example.com"]},"languages":["es","en"],"accounts":{"claude":true,"chatgpt":false,"key":false}}"#
        guide.status.apply(try decode(ready))
        guide.status.apply(.state(.idle))
        guide.microphone = true
        guide.accessibility = true
        guide.inputMonitoring = true
        return guide
    }

    static func decode(_ record: String) throws -> CoreMessage {
        guard let message = try CoreMessage.decode(line: Data(record.utf8)) else { throw RenderError.event }
        return message
    }

}
