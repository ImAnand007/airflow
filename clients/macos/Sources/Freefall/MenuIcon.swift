import AppKit
import FreefallCore
import FreefallProtocol
import FreefallUI

/// The two looks the cloud in the menu bar can take.
enum MenuIconLook: CaseIterable {
    /// One colour, following the menu bar appearance.
    case template
    /// The brand gradient, while the core is at work.
    case brand
}

/// What the menu bar cloud needs to know about the core.
struct MenuIconActivity: Equatable {
    /// Current activity of the core.
    var state: CoreState
    /// Whether the current command runs under guide behaviour, whatever the saved mode.
    var isGuiding: Bool
    /// Whether the steps of a guided request are on screen.
    var hasSteps: Bool
    /// Whether a live spoken conversation is on.
    var isConversing: Bool
    /// Whether the app is still fetching models.
    var isDownloading: Bool
}

/// Draws the cloud the status item shows.
enum MenuIcon {
    /// Size of the image the menu bar draws, from the design.
    static let size = NSSize(width: 20, height: 14)

    /// Whether one activity shows the plain cloud or the brand gradient.
    static func look(for activity: MenuIconActivity) -> MenuIconLook {
        if activity.state == .stopped { return .template }
        if activity.state.isWorking { return .brand }
        if activity.isDownloading { return .brand }
        if activity.isConversing { return .brand }
        if activity.isGuiding && activity.hasSteps { return .brand }
        return .template
    }

    /// The image for one look, drawn once and reused so switching does not flicker.
    static func image(for look: MenuIconLook) -> NSImage {
        let image = NSImage(size: size, flipped: true) { bounds in
            draw(in: bounds, isBrand: look == .brand)
            return true
        }
        image.isTemplate = look == .template
        return image
    }

    private static func draw(in bounds: CGRect, isBrand: Bool) {
        let path = cloudPath(in: bounds)
        guard let context = NSGraphicsContext.current?.cgContext else { return }

        context.addPath(path)
        guard isBrand, let gradient = gradient() else {
            context.setFillColor(NSColor.black.cgColor)
            context.fillPath()
            return
        }

        context.clip()
        context.drawLinearGradient(gradient, start: CGPoint(x: bounds.minX, y: bounds.minY),
                                   end: CGPoint(x: bounds.maxX, y: bounds.maxY), options: [])
    }

    private static func gradient() -> CGGradient? {
        CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB), colors: CloudBrand.gradientColors as CFArray,
                   locations: CloudBrand.gradientLocations)
    }
}

private extension CoreState {
    var isWorking: Bool {
        switch self {
        case .listening, .thinking, .acting: return true
        case .loading, .idle, .stopped: return false
        }
    }
}
