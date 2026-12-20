import FreefallProtocol
import SwiftUI

/// The "what it sees" card: always, or only when the window does not describe itself.
struct ScreenSeeSection: View {
    let settings: FreefallProtocol.Settings
    let strings: Strings
    let select: (WritableKeyPath<Changes, Bool?>, Bool) -> Void

    var body: some View {
        SettingsSection(strings(ScreenCopy.seeHeading)) {
            SettingsCard {
                SettingsRow(strings.copy(.lookAlways), hint: strings(ScreenCopy.alwaysHint)) {
                    Flip(on: settings.lookAlways, label: strings.copy(.lookAlways)) {
                        select(\.lookAlways, !settings.lookAlways)
                    }
                }
                SettingsRow(strings(ScreenCopy.lookOnlyWhenNeeded),
                            hint: strings(ScreenCopy.lookOnlyWhenNeededHint), last: true) {
                    Flip(on: settings.look, label: strings(ScreenCopy.lookOnlyWhenNeeded)) {
                        select(\.look, !settings.look)
                    }
                    .disabled(settings.lookAlways)
                    .opacity(settings.lookAlways ? Design.Alpha.dimmed : 1)
                }
            }
        }
    }
}

/// The verification card: a fast model checks the result with the chosen model.
struct ScreenVerifySection: View {
    let guide: Guide
    let settings: FreefallProtocol.Settings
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
