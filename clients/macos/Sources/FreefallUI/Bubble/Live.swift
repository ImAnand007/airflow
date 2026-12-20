import FreefallCore
import FreefallProtocol
import Foundation

extension Message {
    package static func live(
        _ status: CoreStatus, strings: Strings, now: ContinuousClock.Instant = .now
    ) -> Self? {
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
