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
        QuestionStack(spacing: Metrics.gap, minimum: minimum, maximum: maximum) {
            FlowText(title, size: titleSize, weight: .semibold, lineHeight: Metrics.lineHeight)
                .foregroundStyle(palette.ink)
            if !detail.isEmpty {
                FlowText(detail, size: Design.TypeSize.detail, lineHeight: Metrics.lineHeight)
                    .foregroundStyle(palette.muted)
            }
            HStack(spacing: Design.Space.actions) {
                Button { reply(true) } label: {
                    FlowText(strings.text(.yes), size: Design.TypeSize.body, weight: .semibold,
                             lineHeight: Metrics.lineHeight)
                }.buttonStyle(QuestionButton(primary: true))
                Button { reply(false) } label: {
                    FlowText(strings.text(.no), size: Design.TypeSize.body, weight: .medium,
                             lineHeight: Metrics.lineHeight)
                }.buttonStyle(QuestionButton())
            }
        }
        .padding(.top, Metrics.top + Metrics.border)
        .padding(.leading, Metrics.side + Metrics.border)
        .padding(.trailing, Metrics.side + Metrics.border)
        .padding(.bottom, Metrics.bottom + Metrics.border)
        .glass(compact ? Design.panelRadius : Design.pillRadius, pill: true)
    }

    private var titleSize: CGFloat {
        compact ? Design.TypeSize.body : Design.TypeSize.lead
    }

    private var minimum: CGFloat {
        guard !compact else { return 0 }
        let width = practice ? Design.practiceQuestionWidth : Design.questionWidth
        return width - 2 * Metrics.side
    }

    private var maximum: CGFloat {
        compact ? Design.bubbleWidth - 2 * Metrics.side : .infinity
    }
}

/// Lays the question out at the width of its widest child, so the two answers share it.
private struct QuestionStack: Layout {
    let spacing: CGFloat
    let minimum: CGFloat
    let maximum: CGFloat

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let widest = subviews.map { $0.sizeThatFits(.unspecified).width }.max() ?? 0
        let width = min(max(widest, minimum), min(proposal.width ?? maximum, maximum))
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
            .padding(.horizontal, Metrics.buttonInset)
            .padding(.trailing, Metrics.buttonNudge)
            .frame(maxWidth: .infinity, minHeight: Design.control)
            .foregroundStyle(primary ? palette.paper : palette.ink)
            .background(primary ? palette.ink : palette.paper.opacity(Design.Alpha.button), in: shape)
            .overlay(shape.strokeBorder(palette.shade.opacity(primary ? 0 : Design.Alpha.border)))
            .opacity(configuration.isPressed ? 0.7 : 1)
    }
}

private enum Metrics {
    static let border: CGFloat = Design.Space.hairline
    static let gap: CGFloat = Design.Space.inline
    static let top: CGFloat = Design.Space.section
    static let side: CGFloat = Design.Space.section
    static let bottom: CGFloat = Design.Space.group
    static let lineHeight: Double = Design.bubbleLineHeight
    /// The design declares the two answers' side padding inside their own width.
    static let buttonInset: CGFloat = Design.Space.group
    /// A button label is centred on its ink, not on the advance, so the label sits a hair left.
    static let buttonNudge: CGFloat = 1
}
