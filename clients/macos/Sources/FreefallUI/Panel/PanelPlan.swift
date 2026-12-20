import FreefallCore
import FreefallProtocol

/// The steps the core reported and where the plan stands among them.
struct PanelPlan {
    let rows: [PanelStep]
    /// The step the plan is on, one-based, when the core reported one.
    let number: Int?
    /// How many steps the plan has, when the core reported it.
    let total: Int?
    /// The app the command works in.
    let app: String?
    /// The words of the request, without the guillemets the panel adds.
    let transcript: String?

    init(_ status: CoreStatus) {
        let known = status.steps
        let running = known.firstIndex { !$0.succeeded }
        total = known.compactMap(\.of).max()
        number = running.map { known[$0].step ?? $0 + 1 }
        app = status.action?.app ?? status.backgroundApp
        transcript = status.transcript?.displayText
        rows = Self.steps(known, running: running, total: total)
    }

    private static func steps(_ known: [Action], running: Int?, total: Int?) -> [PanelStep] {
        var rows = known.enumerated().map { offset, action in
            PanelStep(id: offset, kind: kind(offset, running: running),
                      number: action.step ?? offset + 1, text: action.description ?? action.line)
        }
        guard let last = known.last, let number = last.step, let total, number < total else { return rows }

        for extra in (number + 1)...total {
            rows.append(PanelStep(id: rows.count, kind: .pending, number: extra, text: ""))
        }
        return rows
    }

    private static func kind(_ offset: Int, running: Int?) -> PanelStep.Kind {
        guard let running else { return .done }
        if offset < running { return .done }
        return offset == running ? .current : .pending
    }
}

/// One numbered line of the plan the panel shows while it works or guides.
struct PanelStep: Identifiable {
    enum Kind { case done, current, pending }

    let id: Int
    let kind: Kind
    let number: Int
    let text: String
}
