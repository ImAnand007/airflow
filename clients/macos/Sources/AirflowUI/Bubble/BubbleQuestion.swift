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
            answers
        }
        .padding(.top, top + Metrics.border)
        .padding(.leading, side + Metrics.border)
        .padding(.trailing, side + Metrics.border)
        .padding(.bottom, bottom + Metrics.border)
        .glass(compact ? Design.panelRadius : Design.pillRadius, pill: true)
    }

    @ViewBuilder private var answers: some View {
        if isFull {
            AnswerRow(spacing: Design.Space.actions, primary: Metrics.primaryBase,
                      secondary: Metrics.secondaryBase) {
                answer(true)
                answer(false)
            }
        } else {
            HStack(spacing: Design.Space.actions) {
                answer(true)
                answer(false)
            }
        }
    }

    private func answer(_ primary: Bool) -> some View {
        Button { reply(primary) } label: {
            FlowText(strings.text(primary ? .yes : .no), size: Design.TypeSize.body,
                     weight: primary ? .semibold : .medium, lineHeight: Metrics.lineHeight)
        }.buttonStyle(QuestionButton(primary: primary, full: isFull))
    }

    private var titleSize: CGFloat {
        compact ? Design.TypeSize.body : Design.TypeSize.lead
    }

    /// The full question on screen, as opposed to the compact tile and the practice card.
    private var isFull: Bool { !compact && !practice }

    private var top: CGFloat { isFull ? Metrics.fullTop : Metrics.tileTop }
    private var side: CGFloat { isFull ? Metrics.fullSide : Metrics.tileSide }
    private var bottom: CGFloat { isFull ? Metrics.fullBottom : Metrics.tileBottom }

    private var minimum: CGFloat {
        guard !compact else { return 0 }
        guard isFull else { return Design.practiceQuestionWidth - 2 * Metrics.tileSide }
        return Design.questionWidth - 2 * (Metrics.fullSide + Metrics.border)
    }

    private var maximum: CGFloat {
        compact ? Design.bubbleWidth - 2 * Metrics.tileSide : .infinity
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

/// Sizes the two answers the way the design's flex row does: each one starts at its own padding and
/// border, and the width left over is shared equally, so the primary answer is the wider of the two.
private struct AnswerRow: Layout {
    let spacing: CGFloat
    let primary: CGFloat
    let secondary: CGFloat

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let height = subviews.map { $0.sizeThatFits(.unspecified).height }.max() ?? 0
        return CGSize(width: proposal.width ?? 0, height: height)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        let shared = (bounds.width - spacing - primary - secondary) / 2
        let widths = [primary + shared, secondary + shared]

        var left = bounds.minX
        for (index, subview) in subviews.enumerated() {
            subview.place(at: CGPoint(x: left, y: bounds.minY), anchor: .topLeading,
                          proposal: ProposedViewSize(width: widths[index], height: bounds.height))
            left += widths[index] + spacing
        }
    }
}

private struct QuestionButton: ButtonStyle {
    var primary = false
    var full = false
    @Environment(\.colorScheme) private var scheme

    func makeBody(configuration: Configuration) -> some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: Design.buttonRadius)
        return configuration.label
            .padding(.horizontal, inset)
            .padding(.trailing, full ? Metrics.fullNudge : Metrics.buttonNudge)
            .frame(maxWidth: .infinity, minHeight: Design.control)
            .foregroundStyle(primary ? palette.paper : palette.ink)
            .background(primary ? palette.ink : palette.paper.opacity(Design.Alpha.button), in: shape)
            .overlay(shape.strokeBorder(palette.shade.opacity(primary ? 0 : Design.Alpha.border)))
            .opacity(configuration.isPressed ? 0.7 : 1)
    }

    private var inset: CGFloat {
        guard full else { return Metrics.buttonInset }
        return primary ? Metrics.primaryInset : Metrics.secondaryInset
    }
}

private enum Metrics {
    static let border: CGFloat = Design.Space.hairline
    static let gap: CGFloat = Design.Space.inline
    /// The compact tile and the practice card keep the insets they shipped with.
    static let tileTop: CGFloat = Design.Space.section
    static let tileSide: CGFloat = Design.Space.section
    static let tileBottom: CGFloat = Design.Space.group
    /// The full question on screen: 16 pt of padding inside the 1 pt border of its 300 pt box.
    static let fullTop: CGFloat = Design.Space.control
    static let fullSide: CGFloat = Design.Space.control
    static let fullBottom: CGFloat = Design.Space.section
    static let lineHeight: Double = Design.bubbleLineHeight
    /// The design declares the answers' side padding inside their own width: 20 pt for the primary
    /// answer, 16 pt plus the 1 pt border for the other.
    static let primaryInset: CGFloat = Design.Space.primary
    static let secondaryInset: CGFloat = Design.Space.control
    static let primaryBase: CGFloat = 2 * primaryInset
    static let secondaryBase: CGFloat = 2 * (secondaryInset + border)
    /// The compact tile's answers share one inset, and their label sits a hair left of the centre.
    static let buttonInset: CGFloat = Design.Space.group
    static let buttonNudge: CGFloat = 1
    /// The full question centres each answer on its own padding, with no nudge.
    static let fullNudge: CGFloat = 0
}
