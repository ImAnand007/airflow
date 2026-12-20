import FreefallProtocol
import SwiftUI

private enum Words {
    static let planner = Phrase("Planner", "Planificador")
    static let model = Phrase("Model", "Modelo")
    static let modelHint = Phrase("Choose from the provider's list or type an id.",
                                  "Elegí de la lista del proveedor o escribí un id.")
    static let priority = Phrase("Priority", "Prioridad")
    static let recover = Phrase("Switch model when stuck", "Cambiar de modelo si se traba")
    static let recoverHint = Phrase("After two steps with no effect I move to a more capable one, once.",
                                    "Tras dos pasos sin efecto paso a uno más capaz, una vez.")
}

/// What the planner uses for a whole task: its model, its priority and its second attempt.
struct PlannerCard: View {
    let strings: Strings
    let account: Account
    let policy: IntelligencePolicy
    let save: (IntelligencePolicy) -> Void

    var body: some View {
        SettingsSection(strings(Words.planner)) {
            SettingsCard {
                SettingsRow(strings(Words.model), hint: strings(Words.modelHint)) {
                    AccountSelect(label: strings(Words.model), options: modelOptions,
                                  selection: policy.model) { pick(\.model, $0) }
                }
                SettingsRow(strings(Words.priority)) {
                    SettingsSegmented(label: strings(Words.priority), options: priorities,
                                      selection: policy.profile) { pick(\.profile, $0) }
                }
                SettingsRow(strings(Words.recover), hint: strings(Words.recoverHint), last: true) {
                    Flip(on: policy.allowRecovery, label: strings(Words.recover)) {
                        var updated = policy
                        updated.allowRecovery.toggle()
                        save(updated)
                    }
                    .disabled(account != .key)
                }
            }
        }
    }

    private var priorities: [(value: String, title: String)] {
        [ModelRecommendation.balanced, .fast, .precise]
            .map { ($0.rawValue, strings.intelligence($0.label)) }
    }

    private var modelOptions: [AccountSelect<String>.Option] {
        let menu = ModelMenu(models: account.menuModels, role: .general)
        let automatic = AccountSelect<String>.Option(value: "", title: strings.intelligence(.automatic))

        return [automatic]
            + menu.recommended.map { option($0, in: menu, section: strings.intelligence(.recommended)) }
            + menu.others.map { option($0, in: menu, section: strings.intelligence(.otherModels)) }
    }

    private func option(_ model: PlannerModel, in menu: ModelMenu,
                        section: String) -> AccountSelect<String>.Option {
        let detail = menu.title(for: model, strings: strings, marksTextOnly: account.requiresKey)

        return AccountSelect<String>.Option(value: model.id, title: model.name, detail: detail, section: section)
    }

    private func pick(_ field: WritableKeyPath<IntelligencePolicy, String>, _ value: String) {
        var updated = policy
        updated[keyPath: field] = value
        save(updated)
    }
}
