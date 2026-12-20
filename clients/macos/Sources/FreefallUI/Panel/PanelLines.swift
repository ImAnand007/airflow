import Foundation
import FreefallCore
import FreefallProtocol

/// The lines the panel shows under the name and in the last command card.
@MainActor struct PanelLines {
    let guide: Guide
    private var strings: Strings { guide.strings }
    private var status: CoreStatus { guide.status }

    private enum Words {
        static let workingIn = Phrase("Working in", "Trabajando en")
        static let guiding = Phrase("Guiding", "Guiando")
        static let step = Phrase("step", "paso")
        static let readyWithoutScreen = Phrase("Ready, without seeing the screen", "Listo, sin ver la pantalla")
        static let noModel = Phrase("without a model", "sin modelo")
    }

    /// The line under the name for one state of the panel.
    func subtitle(for phase: PanelPhase) -> String {
        switch phase {
        case .resting: resting
        case .working: working
        case .guiding: guiding
        case .conversing: strings.copy(.liveConversation)
        case .warning: warning
        case .downloading: strings.copy(.downloading)
        }
    }

    /// How long the last command took and whether a model was used.
    var timing: String {
        guard let elapsed = status.elapsed else { return status.answer?.content.text ?? strings.text(.idle) }
        let seconds = Double(elapsed / .milliseconds(1)) / 1000
        let duration = seconds.formatted(
            .number.locale(Locale(identifier: strings.spanish ? "es_AR" : "en")).precision(.fractionLength(1)))
        let line = "\(strings.copy(.finished)) \(duration) s"
        return status.answer == nil ? "\(line) · \(strings(Words.noModel))" : line
    }

    private var resting: String {
        if let failure = guide.failure { return strings.text(failure) }
        if !guide.granted && (status.state == .stopped || status.state == .idle) { return strings.text(.refresh) }
        if let error = status.error { return error.message }
        if status.state == .idle { return strings.text(.idle) }
        return MenuModel(status, strings: strings).line
    }

    private var working: String {
        var parts: [String] = []
        if let app = status.action?.app ?? status.backgroundApp {
            parts.append("\(strings(Words.workingIn)) \(app)")
        }
        if let action = status.action {
            let progress = strings.progressLine(action)
            if !progress.isEmpty { parts.append(progress) }
        }
        return parts.isEmpty ? strings.text(.acting) : parts.joined(separator: " · ")
    }

    private var guiding: String {
        guard let action = status.action, let step = action.step, let total = action.of else {
            return strings(Words.guiding)
        }
        return "\(strings(Words.guiding)) · \(strings(Words.step)) \(strings.copy(.stepOf(step, total)))"
    }

    private var warning: String {
        guard let warning = guide.warning, strings.warningNeedsScreenRecording(warning) else { return resting }
        return strings(Words.readyWithoutScreen)
    }
}
