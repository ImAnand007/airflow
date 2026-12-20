import FreefallProtocol
import SwiftUI

package struct Bubble: View {
    let message: Message
    let strings: Strings
    let reply: (Bool) -> Void
    var interval: Double?
    private var practice: Bool { interval != nil }
    var compact = false
    package var level: Double?
    package var looked: Looked?
    package var dismiss: (() -> Void)?
    package var answerLayout: AnswerLayout?
    @Environment(\.colorScheme) private var scheme
    private var palette: Palette { Palette(scheme) }

    package init(_ message: Message, strings: Strings, compact: Bool = false, reply: @escaping (Bool) -> Void) {
        self.message = message
        self.strings = strings
        self.compact = compact
        self.reply = reply
    }

    package var body: some View {
        if case .question(let title, let detail) = message {
            BubbleQuestion(title: title, detail: detail, strings: strings, compact: compact,
                           practice: practice, reply: reply)
        } else {
            HStack(alignment: contentAlignment, spacing: Design.Space.inline) { content }
                .padding(.leading, Design.Space.section)
                .padding(.trailing, expanded ? Design.Space.control : Design.Space.inset)
                .padding(.horizontal, Metrics.border)
                .padding(.vertical, expanded ? Design.Space.group + Metrics.border : Design.Space.compact)
                .frame(minWidth: minimum, minHeight: Design.control)
                .background { if case .listening = message { Aura(level: level) } }
                .glass(expanded ? Design.panelRadius : Design.pillRadius, pill: true)
        }
    }

    var contentAlignment: VerticalAlignment {
        if case .answer = message, dismiss != nil { return .center }
        return expanded ? .top : .center
    }

    private var expanded: Bool {
        switch message {
        case .failure, .answer, .privacy: true
        default: false
        }
    }

    private var minimum: CGFloat? {
        guard case .listening = message else { return nil }
        return practice ? Design.demoListeningWidth : compact ? Design.listeningWidth : Design.liveListeningWidth
    }

    @ViewBuilder private var content: some View {
        switch message {
        case .rest(let hint):
            Logo(Design.logoWidth)
            Text(hint).designLine().foregroundStyle(palette.muted)
        case .listening(let words):
            Speech(text: words, interval: interval ?? Design.wordInterval)
        case .thinking(let text):
            Logo(Design.logoWidth)
            lines(text, tone: palette.muted)
        case .answer(let text):
            Logo(Design.logoWidth)
            if let answerLayout {
                let answer = Text(verbatim: text).designLine().fixedSize(horizontal: false, vertical: true)
                answer.hidden().frame(maxHeight: answerLayout.textHeight).overlay {
                    ScrollView { answer }.scrollBounceBehavior(.basedOnSize)
                }
            } else {
                lines(text).frame(maxWidth: .infinity, alignment: .leading)
            }
            if let dismiss {
                Button(action: dismiss) { Image(systemName: "xmark.circle") }
                    .buttonStyle(Press(height: Design.chipHeight))
                    .accessibilityLabel(dismissLabel)
            }
        case .acting(let text, let count):
            Glyph.pointer.foregroundStyle(palette.muted)
            lines(text)
            progress(count)
        case .background(let text, let count):
            Logo(Design.logoWidth)
            lines(text)
            progress(count)
        case .looking(let text):
            IconView(.eye, size: Design.iconSize, weight: Metrics.eyeWeight, color: palette.ink)
            Text(verbatim: text).designLine()
        case .checking(let text):
            Logo(Design.logoWidth)
            Text(verbatim: text).designLine()
        case .guiding(let step, let text, let place):
            StepDisc(step)
            Text(verbatim: text).designLine()
            progress(place)
        case .conversing(let text):
            SpeakingBars()
            Text(verbatim: text).designLine()
        case .done(let text):
            Glyph.check.foregroundStyle(palette.success)
            Text(text).designLine()
        case .failure(let text):
            Glyph.failure.foregroundStyle(palette.failure)
            Text(verbatim: text).designLine().frame(maxWidth: .infinity, alignment: .leading)
        case .stopped(let text):
            Glyph.stop.foregroundStyle(palette.failure)
            Text(text).designLine()
        case .password(let text):
            Glyph.password.foregroundStyle(palette.muted)
            Text(verbatim: text).designLine()
        case .privacy(let text):
            Glyph.privacy.foregroundStyle(palette.muted)
            Text(text).designLine().frame(maxWidth: .infinity, alignment: .leading)
        case .question: EmptyView()
        }
    }

    var dismissLabel: String { strings.intelligence(.close) }

    /// What was pictured for the planner, while the bubble thinks or acts.
    var lookedLine: String? {
        guard let looked else { return nil }
        switch message {
        case .thinking, .acting: return strings.copy(.lookedAt(looked.app))
        default: return nil
        }
    }

    @ViewBuilder private func lines(_ text: String, tone: Color? = nil) -> some View {
        let primary = tone ?? palette.ink
        if let line = lookedLine {
            VStack(alignment: .leading, spacing: Design.Space.caption) {
                Text(verbatim: text).designLine().foregroundStyle(primary)
                Text(verbatim: line).figtree(Design.TypeSize.caption).foregroundStyle(palette.muted)
            }
        } else {
            Text(verbatim: text).designLine().foregroundStyle(primary)
        }
    }

    @ViewBuilder private func progress(_ text: String) -> some View {
        if !text.isEmpty {
            Text(verbatim: text).figtree(Design.TypeSize.caption).foregroundStyle(palette.muted)
        }
    }
}

private enum Metrics {
    /// The design draws its border inside the box, so the surface has to pay for it.
    static let border: CGFloat = Design.Space.hairline
    /// SwiftUI's own line box for Figtree falls short of what `lineHeight * size` asks for, so the
    /// gap between the lines and the leading above the first one carry the design's box.
    static let lineSpacing: CGFloat = 2.5
    static let lineLeading: CGFloat = 0.75
    static let eyeWeight: CGFloat = 1.7
}

private extension View {
    /// Sets the copy of a bubble on the design's line box.
    func designLine(_ size: CGFloat = Design.TypeSize.body) -> some View {
        let scale = size / Design.TypeSize.body
        return lineSpacing(Metrics.lineSpacing * scale).padding(.vertical, Metrics.lineLeading * scale)
    }
}
