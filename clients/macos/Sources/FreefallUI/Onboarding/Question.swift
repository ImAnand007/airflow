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
            ).fixedSize(horizontal: false, vertical: true)
            Text(strings.copy(.sendMailDetail)).figtree(Design.TypeSize.detail).lineHeight(
                Design.bubbleLineHeight, size: Design.TypeSize.detail
            ).foregroundStyle(palette.muted)
            HStack(spacing: Design.Space.actions) {
                Button(strings.copy(.trySend)) { answer(true) }.buttonStyle(QuestionButton(primary: true))
                Button(strings.copy(.skip)) { answer(false) }.buttonStyle(QuestionButton())
            }
        }
        .padding(.top, Design.Space.section).padding(.horizontal, Design.Space.section)
        .padding(.bottom, Design.Space.group)
        .frame(width: Design.practiceQuestionWidth, alignment: .leading)
        .glass(Design.panelRadius, pill: true)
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
            .frame(maxWidth: .infinity, minHeight: Design.control)
            .foregroundStyle(primary ? palette.paper : palette.ink)
            .background(primary ? palette.ink : palette.paper.opacity(Design.Alpha.button), in: shape)
            .overlay(shape.strokeBorder(palette.shade.opacity(primary ? 0 : Design.Alpha.border)))
            .opacity(configuration.isPressed ? 0.7 : 1)
    }
}
