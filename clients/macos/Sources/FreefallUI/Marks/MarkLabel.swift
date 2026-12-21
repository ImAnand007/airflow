import AppKit
import CoreGraphics
import SwiftUI

private enum Metrics {
    /// The design's semibold instance of Figtree, the same one the rest of the copy is set in.
    static let weight: Font.Weight = .semibold
    static let size: CGFloat = Design.labelSize
    /// Room around the label's one line of text, as in the design's 7px 13px padding.
    static let paddingX: CGFloat = 13
    static let paddingY: CGFloat = 7
}

/// The dark label the design draws beside an arrow, with its one line of semibold text.
package struct MarkLabel {
    package let text: String
    package let size: CGSize
    private let line: CGFloat

    package init(_ text: String) {
        self.text = text
        let font = Self.face.font
        line = CTFontGetAscent(font) + CTFontGetDescent(font) + CTFontGetLeading(font)
        size = text.isEmpty ? .zero : CGSize(width: ceil(Self.width(of: text)) + 2 * Metrics.paddingX,
                                             height: line + 2 * Metrics.paddingY)
    }

    /// The label's own layer, at the frame the layout gave it.
    @MainActor
    package func layer(at frame: CGRect, scale: CGFloat) -> CALayer {
        let background = CALayer()
        background.frame = frame
        background.cornerRadius = Design.labelRadius
        background.backgroundColor = Design.labelColor.cgColor

        let text = CATextLayer()
        text.contentsScale = scale
        text.string = self.text
        text.font = Self.face.font
        text.fontSize = Metrics.size
        text.foregroundColor = NSColor.white.cgColor
        text.alignmentMode = .center
        text.truncationMode = .end
        text.frame = CGRect(x: Metrics.paddingX, y: Metrics.paddingY,
                            width: max(0, frame.width - 2 * Metrics.paddingX), height: line)
        background.addSublayer(text)
        return background
    }

    private static func width(of text: String) -> CGFloat {
        let attributed = NSAttributedString(string: text, attributes: [.font: face.font])
        return CTLineGetTypographicBounds(CTLineCreateWithAttributedString(attributed), nil, nil, nil)
    }

    private static let face = FlowFace(size: Metrics.size, weight: Metrics.weight)
}
