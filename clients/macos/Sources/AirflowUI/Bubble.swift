import AirflowProtocol
import SwiftUI

package struct Bubble: View {
    let message: Message
    let strings: Strings
    let reply: (Bool) -> Void
    var interval: Double?
    private var practice: Bool { interval != nil }
    var compact = false
    package var meter: SpeechMeter?
    package var looked: Looked?
    package var dismiss: (() -> Void)?
    /// Opens the page where a model is connected, for a request that needed one.
    package var connect: (() -> Void)?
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
            surface
        }
    }

    private var surface: some View {
        HStack(alignment: contentAlignment, spacing: Metrics.gap) { content }
            .padding(.leading, leading + Metrics.border)
            .padding(.trailing, trailing + Metrics.border)
            .padding(.vertical, vertical)
            .frame(minWidth: minimum, minHeight: expanded ? nil : Metrics.minHeight)
            .background { if case .listening = message { Aura(level: meter?.level).padding(Metrics.border) } }
            .glass(expanded ? Design.panelRadius : Design.pillRadius, pill: true)
    }

    var contentAlignment: VerticalAlignment {
        if case .answer = message, dismiss != nil { return .center }
        if case .failure = message, connect != nil { return .center }
        return expanded ? .top : .center
    }

    private var expanded: Bool {
        switch message {
        case .failure, .answer: true
        default: false
        }
    }

    private var leading: CGFloat { expanded ? Metrics.panelLeading : Metrics.pillLeading }
    private var trailing: CGFloat { expanded ? Metrics.panelTrailing : Metrics.pillTrailing }
    private var vertical: CGFloat { expanded ? Metrics.panelVertical + Metrics.border : Metrics.pillVertical }

    private var minimum: CGFloat? {
        guard case .listening = message else { return nil }
        return practice ? Design.demoListeningWidth : compact ? Design.listeningWidth : Design.liveListeningWidth
    }

    @ViewBuilder private var content: some View {
        switch message {
        case .rest(let hint):
            Cloud()
            copy(hint, tone: palette.muted)
        case .listening(let words):
            Speech(text: words, interval: interval)
        case .thinking(let text):
            Cloud()
            lines(text, tone: palette.muted)
        case .answer(let text):
            Cloud()
            answer(text)
            if let dismiss {
                Button(action: dismiss) { Image(systemName: "xmark.circle") }
                    .buttonStyle(Press(height: Design.chipHeight))
                    .accessibilityLabel(dismissLabel)
            }
        case .acting(let text, let count):
            Glyph.pointer.foregroundStyle(palette.muted)
            copy(text)
            progress(count)
        case .background(let text, let count):
            Cloud()
            copy(text)
            progress(count)
        case .looking(let text):
            IconView(.eye, size: Design.iconSize, weight: Metrics.eyeWeight, color: palette.ink)
            copy(text)
        case .checking(let text):
            Cloud()
            copy(text)
        case .guiding(let step, let text, let place):
            StepDisc(step)
            copy(text)
            progress(place)
        case .conversing(let text):
            SpeakingBars()
            copy(text)
        case .done(let text):
            Glyph.check.foregroundStyle(palette.success)
            copy(text)
        case .failure(let text):
            Glyph.failure.foregroundStyle(palette.failure)
            copy(text).frame(maxWidth: .infinity, alignment: .leading)
            if let connect {
                Button(strings.openProviders, action: connect).buttonStyle(Press(height: Design.chipHeight)).fixedSize()
            }
        case .stopped(let text):
            Glyph.stop.foregroundStyle(palette.failure)
            copy(text)
        case .password(let text):
            Glyph.password.foregroundStyle(palette.muted)
            copy(text)
        case .question:
            EmptyView()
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

    @ViewBuilder private func answer(_ text: String) -> some View {
        if let answerLayout {
            let measured = copy(text).fixedSize(horizontal: false, vertical: true)
            measured.hidden().frame(maxHeight: answerLayout.textHeight).overlay {
                ScrollView { measured }.scrollBounceBehavior(.basedOnSize)
            }
        } else {
            copy(text).frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    @ViewBuilder private func lines(_ text: String, tone: Color? = nil) -> some View {
        if let line = lookedLine {
            VStack(alignment: .leading, spacing: Design.Space.caption) {
                copy(text, tone: tone)
                caption(line)
            }
        } else {
            copy(text, tone: tone)
        }
    }

    @ViewBuilder private func progress(_ text: String) -> some View {
        if !text.isEmpty { caption(text) }
    }

    private func copy(_ text: String, tone: Color? = nil) -> some View {
        FlowText(text, size: Design.TypeSize.body, weight: .regular, lineHeight: Metrics.lineHeight)
            .foregroundStyle(tone ?? palette.ink)
    }

    private func caption(_ text: String) -> some View {
        FlowText(text, size: Design.TypeSize.caption, weight: .regular, lineHeight: Metrics.lineHeight)
            .foregroundStyle(palette.muted)
    }
}

/// The design's cloud leaves a margin inside its box: the path does not fill the svg view box.
private struct Cloud: View {
    var body: some View {
        Logo(Metrics.cloud).frame(width: Design.logoWidth, height: Metrics.cloudHeight)
    }
}

private enum Metrics {
    /// The design draws its border inside the box, so the surface has to pay for it.
    static let border: CGFloat = Design.Space.hairline
    static let gap: CGFloat = Design.Space.inline
    static let minHeight: CGFloat = Design.control
    static let pillLeading: CGFloat = Design.Space.section
    static let pillTrailing: CGFloat = Design.Space.inset
    static let pillVertical: CGFloat = Design.Space.compact
    static let panelLeading: CGFloat = Design.Space.section
    static let panelTrailing: CGFloat = Design.Space.control
    static let panelVertical: CGFloat = Design.Space.group
    static let lineHeight: Double = Design.bubbleLineHeight
    static let eyeWeight: CGFloat = 1.7
    static let cloud: CGFloat = 20
    static let cloudHeight: CGFloat = 15
}
