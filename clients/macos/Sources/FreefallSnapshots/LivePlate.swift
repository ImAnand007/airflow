import AppKit
import FreefallUI
import SwiftUI

extension Gallery {
    /// Draws a plate as the app does: text fields, menus and scroll views are the real controls, hosted in a
    /// window that stays off screen. Nothing is shown, focused or clicked.
    static func renderLive(_ view: some View, _ name: String, padding: CGFloat) throws {
        _ = NSApplication.shared
        let plate = view.padding(padding).background(Design.desk)
            .environment(\.snapshot, false).environment(\.colorScheme, .light)
        let host = NSHostingView(rootView: plate)
        let size = host.fittingSize
        let window = NSWindow(contentRect: NSRect(origin: LivePlate.offscreen, size: size),
                              styleMask: .borderless, backing: .buffered, defer: false)
        window.appearance = NSAppearance(named: .aqua)
        window.contentView = host
        host.frame = NSRect(origin: .zero, size: size)
        host.layoutSubtreeIfNeeded()
        RunLoop.current.run(until: Date().addingTimeInterval(LivePlate.settle))

        guard let bitmap = LivePlate.bitmap(size: size) else { throw RenderError.image(name) }
        host.cacheDisplay(in: host.bounds, to: bitmap)
        guard let png = bitmap.representation(using: .png, properties: [:]) else { throw RenderError.image(name) }
        try png.write(to: directory.appending(path: "live-" + name + ".png"), options: .atomic)
        print("live-" + name + ".png")
    }
}

private enum LivePlate {
    static let scale: CGFloat = 2
    static let settle: TimeInterval = 1.5
    static let offscreen = CGPoint(x: -20_000, y: -20_000)

    static func bitmap(size: CGSize) -> NSBitmapImageRep? {
        let bitmap = NSBitmapImageRep(
            bitmapDataPlanes: nil, pixelsWide: Int(size.width * scale), pixelsHigh: Int(size.height * scale),
            bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
            colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)
        bitmap?.size = size
        return bitmap
    }
}
