import AppKit
import Testing

@testable import Freefall

@MainActor @Test func theTemplateStatusImageIsATemplateAtTheBarSize() {
    let image = MenuIcon.image(for: .template)

    #expect(image.isTemplate)
    #expect(image.size == NSSize(width: 20, height: 14))
}

@MainActor @Test func theBrandStatusImageKeepsTheBrandColours() {
    let image = MenuIcon.image(for: .brand)

    #expect(!image.isTemplate)
    #expect(image.size == NSSize(width: 20, height: 14))
}

@MainActor @Test func theStatusCloudFillsTheBarBoxAndWidensToTheMiddle() throws {
    let rows = try alphaRows(of: MenuIcon.image(for: .template))

    #expect(rows.count == 14)
    #expect(rows.allSatisfy { $0 > 0 })
    #expect(try #require(rows.first) < rows[7])
    #expect(try #require(rows.last) < rows[7])
    #expect(rows[7] == 20)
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
