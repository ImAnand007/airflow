import SwiftUI

/// A line drawing on the design's 24 point grid, kept as the shapes of its source.
struct Icon: Sendable {
    enum Shape: Sendable {
        case path(String)
        case circle(Double, Double, Double)
        case rect(Double, Double, Double, Double, Double)
    }

    static let grid: CGFloat = 24
    let shapes: [Shape]

    init(_ shapes: [Shape]) { self.shapes = shapes }

    /// The outline in grid units.
    var outline: Path {
        var outline = Path()
        for shape in shapes {
            switch shape {
            case .path(let data): outline.addPath(VectorPath.parse(data))
            case .circle(let x, let y, let radius):
                outline.addEllipse(in: CGRect(x: x - radius, y: y - radius, width: radius * 2, height: radius * 2))
            case .rect(let x, let y, let width, let height, let corner):
                outline.addRoundedRect(in: CGRect(x: x, y: y, width: width, height: height),
                                       cornerSize: CGSize(width: corner, height: corner))
            }
        }
        return outline
    }
}

/// Draws an icon with the round stroke every drawing of the design shares.
struct IconView: View {
    let icon: Icon
    var size: CGFloat = 16
    var weight: CGFloat = 1.7
    var color: Color?

    init(_ icon: Icon, size: CGFloat = 16, weight: CGFloat = 1.7, color: Color? = nil) {
        self.icon = icon
        self.size = size
        self.weight = weight
        self.color = color
    }

    var body: some View {
        let scale = size / Icon.grid
        let stroke = StrokeStyle(lineWidth: weight * scale, lineCap: .round, lineJoin: .round)
        let outline = icon.outline.applying(CGAffineTransform(scaleX: scale, y: scale)).stroke(style: stroke)

        return Group {
            if let color { outline.foregroundStyle(color) } else { outline }
        }.frame(width: size, height: size).accessibilityHidden(true)
    }
}

extension Icon {
    static let chevronDown = Icon([.path("M6 9l6 6 6-6")])
    static let chevronRight = Icon([.path("M9 6l6 6-6 6")])
    static let search = Icon([.circle(11, 11, 6), .path("M20 20l-4.5-4.5")])
    static let check = Icon([.path("M5 12.5l4.5 4.5L19 7.5")])
    static let warning = Icon([.path("M12 4l9 15.5H3z"), .path("M12 10v4.5M12 17v.2")])
    static let failure = Icon([.circle(12, 12, 9), .path("M12 7.5v5.5M12 16.5v.5")])
    static let stop = Icon([.rect(6, 6, 12, 12, 2.5)])
    static let pointer = Icon([.path("M5 3l14 8-6 2-2 6z")])
    static let microphone = Icon([.rect(9, 3, 6, 11, 3), .path("M5 11a7 7 0 0 0 14 0M12 18v3")])
    static let keyboard = Icon([.rect(3, 7, 18, 11, 2.5), .path("M7 11h.2M11 11h.2M15 11h.2M8 14.5h8")])
    static let display = Icon([.rect(3.5, 5, 17, 11.5, 2), .path("M9 20h6M12 16.5V20")])
    static let lock = Icon([.rect(5, 11, 14, 9, 2.5), .path("M8 11V8a4 4 0 0 1 8 0v3")])
    static let shield = Icon([.path("M12 3l7 3v5.5c0 4.5-3 7.6-7 9.5-4-1.9-7-5-7-9.5V6z")])
    static let eye = Icon([.path("M2.5 12s3.5-6.5 9.5-6.5S21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"),
                           .circle(12, 12, 2.8)])
    static let sliders = Icon([.path("M4 7h10M18 7h2M4 17h4M12 17h8"), .circle(16, 7, 2), .circle(10, 17, 2)])
    static let person = Icon([.circle(12, 8.5, 3.5), .path("M5 20c.8-3.6 3.6-5.5 7-5.5s6.2 1.9 7 5.5")])
    static let note = Icon([.path("M6 4h9l4 4v12H6z"), .path("M15 4v4h4M9 12.5h7M9 16h5")])
    static let routine = Icon([.path("M5 9a7 7 0 0 1 12-3l2 2M19 4v4h-4M19 15a7 7 0 0 1-12 3l-2-2M5 20v-4h4")])
    static let book = Icon([.path("M12 6.5c-2-1.5-4.5-2-7.5-2v13c3 0 5.5.5 7.5 2 2-1.5 4.5-2 7.5-2v-13c-3 0-5.5.5-7.5 2z"
                                  + "M12 6.5v13")])
    static let cursor = Icon([.path("M6 4l11 6.5-4.6 1.4 2.8 5-2 1.1-2.8-5L7 16.5z")])
    static let sparkles = Icon([.path("M12 4l1.8 4.6L18.5 10l-4.7 1.4L12 16l-1.8-4.6L5.5 10l4.7-1.4z"),
                                .path("M18 15.5l.8 1.9 1.9.6-1.9.6-.8 1.9-.8-1.9-1.9-.6 1.9-.6z")])
    static let plug = Icon([.path("M9 3v5M15 3v5M7 8h10v4a5 5 0 0 1-10 0zM12 17v4")])
    static let waveform = Icon([.path("M4 12h1.5M8 8v8M11.5 5v14M15 9v6M18.5 11v2")])
}

extension Icon {
    static let box = Icon([.path("M12 3l8 4.5v9L12 21l-8-4.5v-9z"), .path("M4 7.5l8 4.5 8-4.5M12 12v9")])
    static let chart = Icon([.path("M5 20V10M10.5 20V5M16 20v-7M21 20H3")])
    static let about = Icon([.circle(12, 12, 8.5), .path("M12 11v5.5M12 7.6v.2")])
}
