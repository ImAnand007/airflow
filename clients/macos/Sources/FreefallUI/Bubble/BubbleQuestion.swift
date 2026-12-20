import SwiftUI

/// The bubble that asks before an action that sends, deletes or pays.
struct BubbleQuestion: View {
    let title: String
    let detail: String
    let strings: Strings
    let compact: Bool
    let practice: Bool
    let reply: (Bool) -> Void
    @Environment(\.colorScheme) private var scheme

    private var palette: Palette { Palette(scheme) }

    var body: some View {
        QuestionStack(spacing: Design.Space.inline, minimum: minimum, maximum: maximum) {
            Text(verbatim: title).figtree(titleSize, .semibold)
                .questionLine(titleSize)
                .fixedSize(horizontal: false, vertical: true)
            if !detail.isEmpty {
                Text(detail).figtree(Design.TypeSize.detail)
                    .questionLine(Design.TypeSize.detail)
                    .foregroundStyle(palette.muted)
                    .fixedSize(horizontal: false, vertical: true)
            }
            HStack(spacing: Design.Space.actions) {
                Button(strings.text(.yes)) { reply(true) }.buttonStyle(QuestionButton(primary: true))
                Button(strings.text(.no)) { reply(false) }.buttonStyle(QuestionButton())
            }
        }
        .padding([.top, .horizontal], inset).padding(.bottom, bottomInset)
        .glass(compact ? Design.panelRadius : Design.pillRadius, pill: true)
    }

    private var titleSize: CGFloat {
        compact ? Design.TypeSize.body : Design.TypeSize.lead
    }

    private var inset: CGFloat {
        (compact ? Design.Space.section : Design.Space.control) + Metrics.border
    }

    private var bottomInset: CGFloat {
        (compact ? Design.Space.group : Design.Space.section) + Metrics.border
    }

    private var minimum: CGFloat {
        guard !compact else { return 0 }
        let width = practice ? Design.practiceQuestionWidth : Design.questionWidth
        return width - 2 * inset
    }

    private var maximum: CGFloat {
        compact ? Design.bubbleWidth - 2 * inset : .infinity
    }
}

/// Lays the question out at the width of its widest child, so the two answers share it.
private struct QuestionStack: Layout {
    let spacing: CGFloat
    let minimum: CGFloat
    let maximum: CGFloat

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let widest = subviews.map { $0.sizeThatFits(.unspecified).width }.max() ?? 0
        let width = min(max(widest - Metrics.advanceTrim, minimum), min(proposal.width ?? maximum, maximum))
        let heights = subviews.map { $0.sizeThatFits(ProposedViewSize(width: width, height: nil)).height }
        return CGSize(width: width, height: heights.reduce(0, +) + spacing * CGFloat(subviews.count - 1))
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        var top = bounds.minY
        for subview in subviews {
            let height = subview.sizeThatFits(ProposedViewSize(width: bounds.width, height: nil)).height
            subview.place(at: CGPoint(x: bounds.minX, y: top), anchor: .topLeading,
                          proposal: ProposedViewSize(width: bounds.width, height: height))
            top += height + spacing
        }
    }
}

private struct QuestionButton: ButtonStyle {
    var primary = false
    @Environment(\.colorScheme) private var scheme

    func makeBody(configuration: Configuration) -> some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: Design.buttonRadius)
        return configuration.label
            .figtree(Design.TypeSize.body, primary ? .semibold : .medium)
            .padding(.horizontal, Metrics.buttonInset)
            .frame(maxWidth: .infinity, minHeight: Design.control)
            .foregroundStyle(primary ? palette.paper : palette.ink)
            .background(primary ? palette.ink : palette.paper.opacity(Design.Alpha.button), in: shape)
            .overlay(shape.strokeBorder(palette.shade.opacity(primary ? 0 : Design.Alpha.border)))
            .opacity(configuration.isPressed ? 0.7 : 1)
    }
}

private enum Metrics {
    static let border: CGFloat = Design.Space.hairline
    /// The design declares the two answers' side padding inside their own width.
    static let buttonInset: CGFloat = Design.Space.group
    /// SwiftUI's own line box for Figtree falls short of what `lineHeight * size` asks for, so the
    /// gap between the lines and the leading above the one line carry the design's box.
    static let lineSpacing: CGFloat = 2.1
    static let lineLeading: CGFloat = 1.2
    /// The system text engine advances Figtree a hair wider than the browser the design was
    /// measured in, and a question is as wide as its copy, so the difference comes back off.
    static let advanceTrim: CGFloat = 0.42
}

private extension View {
    /// Sets the single line of copy a question shows on the design's line box.
    func questionLine(_ size: CGFloat) -> some View {
        let scale = size / Design.TypeSize.body
        return lineSpacing(Metrics.lineSpacing * scale).padding(.vertical, Metrics.lineLeading * scale)
    }
}
