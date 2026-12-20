import SwiftUI

/// The "send this email" question the guide asks in the direct-action example.
struct PracticeQuestion: View {
    let strings: Strings
    let answer: (Bool) -> Void
    @Environment(\.colorScheme) private var scheme
    private var palette: Palette { Palette(scheme) }

    init(strings: Strings, answer: @escaping (Bool) -> Void) {
        self.strings = strings
        self.answer = answer
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Design.Space.inline) {
            FlowText(strings.copy(.sendMail), size: Design.TypeSize.lead, weight: .semibold,
                     lineHeight: Design.bubbleLineHeight)
                .foregroundStyle(palette.ink)
                .frame(maxWidth: .infinity, alignment: .leading)
            FlowText(strings.copy(.sendMailDetail), size: Design.TypeSize.detail, weight: .regular,
                     lineHeight: Design.bubbleLineHeight)
                .foregroundStyle(palette.muted)
                .frame(maxWidth: .infinity, alignment: .leading)
            HStack(spacing: Design.Space.actions) {
                answerButton(strings.copy(.trySend), primary: true, inset: Metrics.primaryInset) { answer(true) }
                answerButton(strings.copy(.skip), primary: false, inset: Metrics.secondaryInset) { answer(false) }
            }
        }
        .padding(.top, Design.Space.section).padding(.horizontal, Design.Space.section)
        .padding(.bottom, Design.Space.group)
        .padding(Metrics.border)
        .frame(width: Design.practiceQuestionWidth, alignment: .leading)
        .glass(Design.panelRadius, pill: true)
    }

    private func answerButton(_ title: String, primary: Bool, inset: CGFloat, action: @escaping () -> Void) -> some View {
        let shape = RoundedRectangle(cornerRadius: Design.buttonRadius)
        return Button(action: action) {
            FlowText(title, size: Design.TypeSize.body, weight: primary ? .semibold : .medium,
                     lineHeight: Metrics.buttonLine, centred: true)
                .frame(width: Metrics.contentWidth, height: Design.control)
        }
        .buttonStyle(.plain)
        .padding(.horizontal, inset)
        .foregroundStyle(primary ? palette.paper : palette.ink)
        .background(primary ? palette.ink : palette.paper.opacity(Design.Alpha.button), in: shape)
        .overlay(shape.strokeBorder(palette.shade.opacity(primary ? 0 : Design.Alpha.border)))
    }
}

private enum Metrics {
    static let border: CGFloat = 1
    static let primaryInset: CGFloat = 20
    static let secondaryInset: CGFloat = 16 + border
    static let buttonLine = normalLine(Design.TypeSize.body)
    static let contentWidth = (
        Design.practiceQuestionWidth - 2 * border - 2 * Design.Space.section - Design.Space.actions
            - 2 * primaryInset - 2 * secondaryInset
    ) / 2

    /// The browser rounds a `normal` line box up to the device pixel grid.
    static func normalLine(_ size: CGFloat) -> Double {
        Double((size * 2.4).rounded(.up) / 2) / Double(size)
    }
}
