import AppKit
@testable import AirflowCore
import AirflowProtocol
import AirflowSetup
@testable import AirflowUI
import SwiftUI
import Testing

/// Guides whose core is a fake, one for each moment of its life.
@MainActor enum GuideSamples {
    private static let ready = #"{"v":1,"type":"ready","core_version":"1","settings":{"language":"en","#
        + #""activation":"hold","hold_key":"right_option","cloud":"auto","account":"none","#
        + #""conversation":"gemini","conversation_failed":true},"languages":["en","es"],"#
        + #""accounts":{"claude":false,"chatgpt":false,"key":false,"vendors":["#
        + #"{"name":"groq","key_env":"GROQ_API_KEY","local":false,"usable":false},"#
        + #"{"name":"ollama","key_env":null,"local":true,"usable":true}]}}"#

    static func starting() -> Guide {
        Guide(setup: Setup(source: .development, root: URL(filePath: "/unused")), strings: Strings(language: "en"))
    }

    static func running() throws -> Guide {
        let guide = starting()
        guide.status.apply(try #require(try CoreMessage.decode(line: Data(ready.utf8))))
        guide.status.apply(.state(.idle))
        return guide
    }

    static func lost() throws -> Guide {
        let guide = try running()
        guide.status.finish(.disconnected)
        return guide
    }
}

/// What a view draws with its real controls, in a view that belongs to no window.
@MainActor struct Drawing {
    private static let size = NSRect(x: 0, y: 0, width: 700, height: 900)
    private let bitmap: NSBitmapImageRep

    init(_ view: AnyView) throws {
        let host = NSHostingView(rootView: view.environment(\.colorScheme, .light))
        host.frame = Self.size
        try self.init(of: host, in: Self.size)
    }

    init(of view: NSView, in bounds: NSRect) throws {
        view.layoutSubtreeIfNeeded()
        bitmap = try #require(view.bitmapImageRepForCachingDisplay(in: bounds))
        view.cacheDisplay(in: bounds, to: bitmap)
    }

    /// How many separate horizontal bands are drawn differently, one for each row of controls that changed.
    func rowsThatDiffer(from other: Drawing) -> Int {
        let changes = zip(lines, other.lines).map { $0 != $1 }

        return zip(changes, [false] + changes).filter { $0 && !$1 }.count
    }

    private var lines: [Data] {
        guard let pixels = bitmap.bitmapData else { return [] }

        return (0..<bitmap.pixelsHigh).map { line in
            Data(bytes: pixels + line * bitmap.bytesPerRow, count: bitmap.bytesPerRow)
        }
    }
}
