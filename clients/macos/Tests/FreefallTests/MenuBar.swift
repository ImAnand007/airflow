import AppKit
import Testing

@testable import Freefall

@MainActor @Test func theRestingStatusImageIsATemplateAtTheBarSize() {
    let image = MenuIcon.resting()

    #expect(image.isTemplate)
    #expect(image.size == NSSize(width: 18, height: 22))
}

@MainActor @Test func theActiveStatusImageKeepsTheBrandColours() {
    let image = MenuIcon.active()

    #expect(!image.isTemplate)
    #expect(image.size == NSSize(width: 18, height: 22))
}

@MainActor @Test func theStatusCloudIsDrawnInTheMiddleOfTheBar() throws {
    let rows = try alphaRows(of: MenuIcon.resting())

    #expect(rows.count == 22)
    #expect(rows.first == 0 && rows.last == 0)
    #expect(rows[11] > 0)
}

private func alphaRows(of image: NSImage) throws -> [Int] {
    let width = Int(image.size.width)
    let height = Int(image.size.height)
    let bitmap = try #require(NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: width, pixelsHigh: height,
        bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB,
        bytesPerRow: 0, bitsPerPixel: 0))

    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: bitmap)
    image.draw(in: NSRect(origin: .zero, size: image.size), from: .zero, operation: .sourceOver, fraction: 1)
    NSGraphicsContext.restoreGraphicsState()

    return (0..<height).map { y in
        (0..<width).count { x in (bitmap.colorAt(x: x, y: y)?.alphaComponent ?? 0) > 0.5 }
    }
}
