import AirflowProtocol
import SwiftUI

/// When the model gets a picture of the window, over the two choices the core saves.
enum PictureChoice: CaseIterable {
    case everyTurn, whenNeeded, never

    init(_ settings: AirflowProtocol.Settings) {
        self = !settings.look ? .never : settings.lookAlways ? .everyTurn : .whenNeeded
    }

    /// Both saved choices together, so neither can be left contradicting the other.
    var changes: Changes {
        var changes = Changes(\.look, self != .never)
        changes.lookAlways = self == .everyTurn
        return changes
    }

    var title: Phrase {
        switch self {
        case .everyTurn: ScreenCopy.everyTurn
        case .whenNeeded: ScreenCopy.whenNeeded
        case .never: ScreenCopy.never
        }
    }

    var hint: Phrase {
        switch self {
        case .everyTurn: ScreenCopy.everyTurnHint
        case .whenNeeded: ScreenCopy.whenNeededHint
        case .never: ScreenCopy.neverHint
        }
    }
}

/// The "what it sees" card: a picture on every turn, only when it is needed or never.
struct ScreenSeeSection: View {
    let settings: AirflowProtocol.Settings
    let strings: Strings
    let select: (Changes) -> Void

    var body: some View {
        let choice = PictureChoice(settings)

        return SettingsSection(strings(ScreenCopy.seeHeading)) {
            SettingsCard {
                SettingsRow(strings(ScreenCopy.pictures), hint: strings(choice.hint), last: true) {
                    SettingsMenu(label: strings(ScreenCopy.pictures),
                                 options: PictureChoice.allCases.map { (value: $0, title: strings($0.title)) },
                                 selection: choice) { select($0.changes) }
                }
            }
        }
    }
}

/// The verification card: a fast model checks the result with the chosen model.
struct ScreenVerifySection: View {
    let guide: Guide
    let settings: AirflowProtocol.Settings
    let strings: Strings
    let select: (WritableKeyPath<Changes, Bool?>, Bool) -> Void

    var body: some View {
        SettingsSection(strings(ScreenCopy.verificationHeading)) {
            SettingsCard {
                SettingsRow(strings(ScreenCopy.checkResult), hint: strings(ScreenCopy.checkResultHint)) {
                    Flip(on: settings.judge, label: strings(ScreenCopy.checkResult)) {
                        select(\.judge, !settings.judge)
                    }
                }
                SettingsRow(strings(ScreenCopy.checkingModel), last: true) {
                    SettingsMenu(label: strings(ScreenCopy.checkingModel), options: options,
                                 selection: settings.judgeModel, select: choose)
                        .disabled(!settings.judge)
                }
            }
        }
    }

    private func choose(_ model: String) {
        Task { await guide.select(Changes(\.judgeModel, model)) }
    }

    private var options: [(value: String, title: String)] {
        let models = guide.models(for: vendor)
        let planner = (value: "", title: strings(ScreenCopy.plannerModel))
        let choices = models.map { (value: $0, title: $0) }
        let current = settings.judgeModel

        guard !current.isEmpty, !models.contains(current) else { return [planner] + choices }

        return [planner] + choices + [(value: current, title: current)]
    }

    private var vendor: String {
        let account = settings.account.rawValue
        let name = account.split(separator: ":", maxSplits: 1).first.map(String.init) ?? account
        return VendorRegistry.vendor(named: name)?.account ?? name
    }
}
