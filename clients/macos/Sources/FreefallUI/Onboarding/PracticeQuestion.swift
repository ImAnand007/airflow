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
            Text(strings.copy(.sendMail)).figtree(Design.TypeSize.lead, .semibold).lineHeight(
                Design.bubbleLineHeight, size: Design.TypeSize.lead
            ).offset(y: -Metrics.titleDrop).fixedSize(horizontal: false, vertical: true)
            Text(strings.copy(.sendMailDetail)).figtree(Design.TypeSize.detail).lineHeight(
                Design.bubbleLineHeight, size: Design.TypeSize.detail
            ).foregroundStyle(palette.muted)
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
            OnboardingParagraph(
                title, size: Design.TypeSize.body, weight: primary ? .semibold : .medium, tracking: 0,
                lineHeight: Metrics.buttonLine, lift: Metrics.buttonLift,
                color: primary ? palette.paper : palette.ink, alignment: .center)
                .frame(width: Metrics.contentWidth, height: Design.control)
        }
        .buttonStyle(.plain)
        .padding(.horizontal, inset)
        .foregroundStyle(primary ? palette.paper : palette.ink)
        .background(primary ? palette.ink : palette.paper.opacity(Design.Alpha.button), in: shape)
        .overlay(shape.strokeBorder(palette.shade.opacity(primary ? 0 : Design.Alpha.border)))
    }
}

private struct QuestionButton: ButtonStyle {
    var primary = false
    var inset: CGFloat = 16
    @Environment(\.colorScheme) private var scheme

    func makeBody(configuration: Configuration) -> some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: Design.buttonRadius)
        return configuration.label
            .padding(.horizontal, inset)
            .foregroundStyle(primary ? palette.paper : palette.ink)
            .background(primary ? palette.ink : palette.paper.opacity(Design.Alpha.button), in: shape)
            .overlay(shape.strokeBorder(palette.shade.opacity(primary ? 0 : Design.Alpha.border)))
            .opacity(configuration.isPressed ? 0.7 : 1)
    }
}

private enum Metrics {
    static let border: CGFloat = 1
    static let primaryInset: CGFloat = 20
    static let secondaryInset: CGFloat = 16 + border
    static let buttonLine: CGFloat = 17
    static let buttonLift: CGFloat = -0.5
    static let titleDrop: CGFloat = 1
    static let contentWidth = (
        Design.practiceQuestionWidth - 2 * border - 2 * Design.Space.section - Design.Space.actions
            - 2 * primaryInset - 2 * secondaryInset
    ) / 2
}
