import CoreText
import SwiftUI

/// Copy that wraps where the design's browser wraps it: greedily, word by word, on exact line boxes.
///
/// The system text view pushes a word down to keep the last line from holding one word alone, and rounds
/// each line box to a whole pixel, so a paragraph set with it breaks and sits differently from the design.
struct FlowText: View {
    let text: String
    var size = Design.TypeSize.body
    var weight = Font.Weight.regular
    var lineHeight = 1.2
    var tracking: CGFloat = 0
    var centred = false

    /// `tracking` is the CSS letter spacing in points; `centred` centres each line, as `text-align: center`.
    init(_ text: String, size: CGFloat = Design.TypeSize.body, weight: Font.Weight = .regular,
         lineHeight: Double = 1.2, tracking: CGFloat = 0, centred: Bool = false) {
        self.text = text
        self.size = size
        self.weight = weight
        self.lineHeight = lineHeight
        self.tracking = tracking
        self.centred = centred
    }

    var body: some View {
        let face = FlowFace(size: size, weight: weight, tracking: tracking)
        let words = text.split(separator: " ", omittingEmptySubsequences: true).map(String.init)

        return FlowLines(words: words, face: face, lineBox: size * lineHeight, centred: centred) {
            ForEach(Array(words.enumerated()), id: \.offset) { word in
                Text(verbatim: word.element).font(Font(face.font)).tracking(tracking).fixedSize()
            }
        }
        .accessibilityElement(children: .ignore).accessibilityLabel(text)
    }
}

/// The Figtree instance the browser picks for a CSS weight, for measuring and for drawing alike.
struct FlowFace: @unchecked Sendable {
    let font: CTFont
    let tracking: CGFloat

    init(size: CGFloat, weight: Font.Weight, tracking: CGFloat = 0) {
        self.tracking = tracking
        let axis = 0x7767_6874
        let attributes: [CFString: Any] = [
            kCTFontFamilyNameAttribute: Design.family,
            kCTFontVariationAttribute: [axis: Self.cssWeight(weight)]
        ]
        font = CTFontCreateWithFontDescriptor(CTFontDescriptorCreateWithAttributes(attributes as CFDictionary), size, nil)
    }

    /// Where each word of a line starts, and how wide the line is.
    func measure(_ words: ArraySlice<String>) -> (starts: [CGFloat], width: CGFloat) {
        let string = words.joined(separator: " ")
        var attributes: [NSAttributedString.Key: Any] = [.init(kCTFontAttributeName as String): font]
        if tracking != 0 { attributes[.init(kCTTrackingAttributeName as String)] = tracking }
        let attributed = NSAttributedString(string: string, attributes: attributes)
        let line = CTLineCreateWithAttributedString(attributed)
        var starts: [CGFloat] = []
        var index = 0

        for word in words {
            starts.append(CTLineGetOffsetForStringIndex(line, index, nil))
            index += word.utf16.count + 1
        }
        let width = CTLineGetTypographicBounds(line, nil, nil, nil) - CTLineGetTrailingWhitespaceWidth(line)
        return (starts, max(0, width - tracking))
    }

    /// Distance from the top of a line box to the baseline, with the leading split above and below.
    func baseline(in lineBox: CGFloat) -> CGFloat {
        let ascent = CTFontGetAscent(font), descent = CTFontGetDescent(font)
        return (lineBox - ascent - descent) / 2 + ascent
    }

    private static func cssWeight(_ weight: Font.Weight) -> Int {
        switch weight {
        case .medium: 500
        case .semibold: 600
        case .bold: 700
        default: 400
        }
    }
}

private struct FlowLines: Layout {
    let words: [String]
    let face: FlowFace
    let lineBox: CGFloat
    let centred: Bool

    struct Line {
        let range: Range<Int>
        let starts: [CGFloat]
        let width: CGFloat
    }

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let lines = lines(fitting: proposal.width)
        let widest = lines.map(\.width).max() ?? 0
        let width = centred ? max(widest, proposal.width ?? widest) : widest
        return CGSize(width: width, height: CGFloat(lines.count) * lineBox)
    }

    /// Lines are broken for the proposed width, not for the narrower size reported from it: a size rounded to
    /// the pixel grid would otherwise push the last word of a full line down.
    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        let baseline = face.baseline(in: lineBox)

        for (row, line) in lines(fitting: proposal.width ?? bounds.width).enumerated() {
            for (column, index) in line.range.enumerated() {
                let rise = subviews[index].dimensions(in: .unspecified)[.firstTextBaseline]
                let lead = centred ? (bounds.width - line.width) / 2 : 0
                let point = CGPoint(x: bounds.minX + lead + line.starts[column],
                                    y: bounds.minY + CGFloat(row) * lineBox + baseline - rise)
                subviews[index].place(at: point, proposal: .unspecified)
            }
        }
    }

    private func lines(fitting width: CGFloat?) -> [Line] {
        guard !words.isEmpty else { return [] }

        let limit = width ?? .infinity
        var lines: [Line] = []
        var start = 0

        while start < words.count {
            var end = start + 1
            var best = face.measure(words[start..<end])

            while end < words.count {
                let wider = face.measure(words[start..<(end + 1)])
                if wider.width > limit + Self.slack { break }
                best = wider
                end += 1
            }
            lines.append(Line(range: start..<end, starts: best.starts, width: best.width))
            start = end
        }
        return lines
    }

    /// A line that overruns by less than the browser's own layout unit still fits there.
    private static let slack: CGFloat = 1 / 64
}
