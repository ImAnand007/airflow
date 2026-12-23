import Foundation
import AirflowCore
import AirflowProtocol

/// The lines the panel shows under the name and in the last command card.
@MainActor struct PanelLines {
    let guide: Guide
    private var strings: Strings { guide.strings }
    private var status: CoreStatus { guide.status }

    private enum Words {
        static let workingIn = Phrase("Working in", "Trabajando en")
        static let guiding = Phrase("Guiding", "Guiando")
        static let step = Phrase("step", "paso")
        static let notDone = Phrase("Not done", "Sin hacer")
        static let stoppedAfter = Phrase("Stopped after", "Frenado a los")
        static let readyWithoutScreen = Phrase("Ready, without seeing the screen", "Listo, sin ver la pantalla")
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

    /// How long the last command took, and the cloud model that solved it with its cost.
    var timing: String {
        guard let elapsed = status.elapsed else { return status.answer?.content.text ?? strings.text(.idle) }
        let seconds = Double(elapsed / .milliseconds(1)) / 1000
        let duration = seconds.formatted(
            .number.locale(Locale(identifier: strings.spanish ? "es_AR" : "en")).precision(.fractionLength(1)))
        if status.shortfall == .needsModel { return strings(Words.notDone) }
        let opening = status.shortfall == nil ? strings.copy(.finished) : strings(Words.stoppedAfter)
        let line = "\(opening) \(duration) s"
        return status.spent.map { "\(line) · \(strings.spent($0))" } ?? line
    }

    private var resting: String {
        if let failure = guide.failure { return strings.text(failure) }
        if !guide.granted && (status.state == .stopped || status.state == .idle) { return strings.text(.refresh) }
        if let error = status.error, !error.needsModel { return strings.coreMessage(error) }
        if status.state == .idle { return strings.text(.idle) }
        return MenuModel(status, strings: strings).line
    }

    private var working: String {
        let plan = PanelPlan(status)
        var parts: [String] = []
        if let app = plan.app { parts.append("\(strings(Words.workingIn)) \(app)") }
        if let number = plan.number, let total = plan.total {
            parts.append(strings.copy(.stepOf(number, total)))
        }
        return parts.isEmpty ? strings.text(.acting) : parts.joined(separator: " · ")
    }

    private var guiding: String {
        let plan = PanelPlan(status)
        guard let number = plan.number, let total = plan.total else { return strings(Words.guiding) }

        return "\(strings(Words.guiding)) · \(strings(Words.step)) \(strings.copy(.stepOf(number, total)))"
    }

    private var warning: String {
        guard let warning = guide.warning, strings.warningNeedsScreenRecording(warning) else { return resting }
        return strings(Words.readyWithoutScreen)
    }
}
