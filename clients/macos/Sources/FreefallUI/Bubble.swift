import FreefallCore
import FreefallProtocol
import SwiftUI

package enum Message: Equatable {
    case rest(String)
    case listening(String)
    case thinking(String)
    case acting(String, String)
    case question(String, String)
    case answer(String)
    case done(String)
    case failure(String)
    case stopped(String)
    case password(String)
    case privacy(String)
    case background(String, String)

    package static func live(_ status: CoreStatus, strings: Strings, now: ContinuousClock.Instant = .now) -> Self? {
        if let request = LayerModel(status, at: now).question {
            return .question(request.question, request.detail ?? "")
        }
        if let error = status.error, let until = status.errorUntil, until > now { return .failure(error.message) }
        if let answer = status.answer, answer.until > now { return .answer(answer.content.text) }
        if status.isPrivate, [.listening, .thinking].contains(status.state) {
            return .privacy(strings.copy(.privatePage))
        }
        if let until = status.hintUntil, until > now, let key = status.settings?.holdKey {
            return .rest(key == .option ? strings.copy(.hint) : strings.text(.holdHint(strings.name(key))))
        }
        if status.working, let action = status.action, let until = status.actionUntil, until > now {
            return working(action, status, strings)
        }
        let words = status.transcript?.text ?? ""
        switch status.state {
        case .listening: return words.contains("•••") ? .password(words) : .listening(words)
        case .thinking: return .thinking(strings.text(.thinking))
        case .acting:
            if let action = status.action { return working(action, status, strings) }
            return .acting(strings.text(.acting), "")
        case .idle, .stopped:
            guard let until = status.completedUntil, until > now else { return nil }
            if status.state == .stopped { return .stopped(strings.text(.stopped)) }
            guard let action = status.action else { return nil }
            let progress = strings.progressLine(action)
            guard action.succeeded else {
                let reason = action.status == "stale" ? strings.copy(.staleAction) : action.status
                return .failure(progress.isEmpty ? reason : "\(reason) · \(progress)")
            }
            return .done(progress.isEmpty ? strings.text(.idle) : progress)
        case .loading: return nil
        }
    }

    private static func working(_ action: Action, _ status: CoreStatus, _ strings: Strings) -> Self {
        let progress = strings.progressLine(action)
        if let app = status.backgroundApp {
            return .background(strings.copy(.continuesIn(app)), progress)
        }
        return .acting(action.description ?? action.line, progress)
    }
}

extension Strings {
    func progressLine(_ action: Action) -> String {
        var parts: [String] = []
        if let step = action.step, let total = action.of, step > 0, total >= step { parts.append(copy(.stepOf(step, total))) }
        if let count = action.count, count > 0 { parts.append("×\(count)") }
        return parts.joined(separator: " · ")
    }
}

package struct AnswerLayout {
    package static let inset: CGFloat = 36
    package let bottom: CGFloat
    let textHeight: CGFloat

    package init(visible: CGRect, bottom: CGFloat) {
        self.bottom = max(bottom, visible.minY)
        let available = visible.maxY - self.bottom - Self.inset - 2 * Design.Space.group
        textHeight = max(Design.chipHeight, available)
    }
}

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
            question(title, detail)
        } else {
            HStack(alignment: contentAlignment, spacing: Design.Space.inline) { content }
                .lineHeight(Design.bubbleLineHeight, size: Design.TypeSize.body)
                .padding(.leading, Design.Space.section).padding(
                    .trailing, expanded ? Design.Space.control : Design.Space.inset
                ).padding(.vertical, expanded ? Design.Space.group : Design.Space.compact)
                .frame(minWidth: minimum, minHeight: Design.control)
                .background { if case .listening = message { Aura(level: level) } }
                .glass(expanded ? Design.panelRadius : Design.pillRadius, pill: true)
        }
    }

    var contentAlignment: VerticalAlignment {
        if case .answer = message { return .center }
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
            Text(hint).foregroundStyle(palette.muted)
        case .listening(let words):
            Speech(text: words, interval: interval ?? Design.wordInterval)
        case .thinking(let text):
            Logo(Design.logoWidth)
            lines(text)
        case .answer(let text):
            Logo(Design.logoWidth)
            if let answerLayout {
                let answer = Text(verbatim: text).fixedSize(horizontal: false, vertical: true)
                answer.hidden().frame(maxHeight: answerLayout.textHeight).overlay {
                    ScrollView { answer }.scrollBounceBehavior(.basedOnSize)
                }
            } else {
                lines(text)
            }
            if let dismiss {
                Button(action: dismiss) { Image(systemName: "xmark.circle") }
                    .buttonStyle(Press(height: Design.chipHeight))
                    .accessibilityLabel(dismissLabel)
            }
        case .acting(let text, let count), .background(let text, let count):
            if case .acting = message { Glyph.pointer.foregroundStyle(palette.muted) } else { Logo(Design.logoWidth) }
            lines(text)
            if !count.isEmpty { Text(verbatim: count).figtree(Design.TypeSize.caption).foregroundStyle(palette.muted) }
        case .done(let text):
            Glyph.check.foregroundStyle(palette.success)
            Text(text)
        case .failure(let text):
            Glyph.failure.foregroundStyle(palette.failure)
            Text(verbatim: text)
        case .stopped(let text):
            Glyph.stop.foregroundStyle(palette.failure)
            Text(text)
        case .password(let text):
            Glyph.password.foregroundStyle(palette.muted)
            Text(verbatim: text)
        case .privacy(let text):
            Glyph.privacy.foregroundStyle(palette.muted)
            Text(text)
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

    @ViewBuilder private func lines(_ text: String) -> some View {
        if let line = lookedLine {
            VStack(alignment: .leading, spacing: Design.Space.caption) {
                Text(verbatim: text)
                Text(verbatim: line).figtree(Design.TypeSize.caption).foregroundStyle(palette.muted)
            }
        } else {
            Text(verbatim: text)
        }
    }

    private func question(_ title: String, _ detail: String) -> some View {
        let small = compact || practice
        let width: CGFloat =
            compact ? Design.bubbleWidth : practice ? Design.practiceQuestionWidth : Design.questionWidth
        let inset = small ? Design.Space.section : Design.Space.control
        let button = (width - 2 * inset - Design.Space.actions) / 2
        return VStack(alignment: .leading, spacing: Design.Space.inline) {
            Text(verbatim: title).figtree(compact ? Design.TypeSize.body : Design.TypeSize.lead, .semibold).fixedSize(
                horizontal: false, vertical: true)
            if !detail.isEmpty { Text(detail).figtree(Design.TypeSize.detail).foregroundStyle(palette.muted) }
            HStack(spacing: Design.Space.actions) {
                Button(strings.text(.yes)) { reply(true) }.buttonStyle(Press(primary: true, width: button))
                Button(strings.text(.no)) { reply(false) }.buttonStyle(Press(width: button))
            }
        }.padding([.top, .horizontal], inset).padding(.bottom, small ? Design.Space.group : Design.Space.section)
            .frame(width: width, alignment: .leading)
            .glass(small ? Design.panelRadius : Design.pillRadius, pill: true)
    }
}
