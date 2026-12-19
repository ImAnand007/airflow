import AppKit
import FreefallUI

enum MenuIcon {
    static let size = NSSize(width: 18, height: 22)

    static func resting() -> NSImage {
        make(isActive: false)
    }

    static func active() -> NSImage {
        make(isActive: true)
    }

    private static func make(isActive: Bool) -> NSImage {
        let image = NSImage(size: size, flipped: true) { bounds in
            draw(in: bounds, isActive: isActive)
            return true
        }
        image.isTemplate = !isActive
        return image
    }

    private static func draw(in bounds: CGRect, isActive: Bool) {
        let width = size.width
        let height = width * CloudBrand.aspectRatio
        let cloud = CGRect(x: bounds.midX - width / 2, y: bounds.midY - height / 2, width: width, height: height)
        let path = cloudPath(in: cloud)
        guard let context = NSGraphicsContext.current?.cgContext else { return }

        context.addPath(path)
        guard isActive, let gradient = gradient() else {
            context.setFillColor(NSColor.black.cgColor)
            context.fillPath()
            return
        }

        context.clip()
        context.drawLinearGradient(gradient, start: CGPoint(x: cloud.minX, y: cloud.minY),
                                   end: CGPoint(x: cloud.maxX, y: cloud.maxY), options: [])
    }

    private static func gradient() -> CGGradient? {
        CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB), colors: CloudBrand.gradientColors as CFArray,
                   locations: CloudBrand.gradientLocations)
    }
}
