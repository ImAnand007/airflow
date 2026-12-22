import FreefallCore
import FreefallProtocol
import Foundation

private enum Text {
    static let conversing = Phrase("I'm listening", "Te escucho")
    static let checking = Phrase("Checking the result…", "Comprobando el resultado…")

    static func looking(_ app: String) -> Phrase {
        Phrase("Looking at \(app)", "Viendo \(app)")
    }
}

extension Message {
    package static func live(
        _ status: CoreStatus, strings: Strings, now: ContinuousClock.Instant = .now
    ) -> Self? {
        if let request = LayerModel(status, at: now).question {
            return .question(request.question, request.detail ?? "")
        }
        if let error = status.error, let until = status.errorUntil, until > now {
            return .failure(strings.coreMessage(error.message))
        }
        if let answer = status.answer, answer.until > now { return .answer(answer.content.text) }
        if status.isChecking, status.working {
            return .checking(strings(Text.checking))
        }
        if status.state == .listening, status.settings?.isConversationActive == true {
            return .conversing(strings(Text.conversing))
        }
        if status.state == .listening, let looked = status.looked {
            return .looking(strings(Text.looking(looked.app)))
        }
        if let guiding = guiding(status, strings, at: now) { return guiding }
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
            return status.action.map { ended($0, strings) }
        case .loading: return nil
        }
    }

    private static func ended(_ action: Action, _ strings: Strings) -> Self {
        if action.status == "stopped" { return .stopped(strings.text(.stopped)) }

        let progress = strings.progressLine(action)
        guard action.succeeded else {
            let reason = strings.copy(action.status == "stale" ? .staleAction : .failedAction)
            return .failure(progress.isEmpty ? reason : "\(reason) · \(progress)")
        }

        return .done(progress.isEmpty ? strings.text(.idle) : progress)
    }

    private static func working(_ action: Action, _ status: CoreStatus, _ strings: Strings) -> Self {
        let progress = strings.progressLine(action)
        if let app = status.backgroundApp {
            return .background(strings.copy(.continuesIn(app)), progress)
        }
        return .acting(action.description ?? action.line, progress)
    }

    private static func guiding(
        _ status: CoreStatus, _ strings: Strings, at now: ContinuousClock.Instant
    ) -> Self? {
        let isGuiding = status.isGuiding || status.settings?.mode == .guide
        guard isGuiding, status.working else { return nil }

        let labels = status.marks.filter { $0.until > now }.compactMap { mark -> String? in
            guard case .draw(let drawing) = mark.content else { return nil }
            return drawing.label
        }
        guard let current = guideSteps(labels).last else { return nil }

        let total = status.steps.compactMap(\.of).max() ?? labels.count
        return .guiding(
            step: current.number, text: current.label,
            progress: strings.copy(.stepOf(current.number, total)))
    }
}

extension Strings {
    /// The place of one step in its plan, empty when the core does not know the length.
    func progressLine(_ action: Action) -> String {
        var parts: [String] = []
        if let step = action.step, let total = action.of, step > 0, total >= step {
            parts.append(copy(.stepOf(step, total)))
        }
        if let count = action.count, count > 0 { parts.append("×\(count)") }
        return parts.joined(separator: " · ")
    }
}
