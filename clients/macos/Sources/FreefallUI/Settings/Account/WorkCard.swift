import FreefallProtocol
import SwiftUI

private enum Words {
    static let work = Phrase("Other jobs", "Otros trabajos")
    static let complex = Phrase("Complex tasks", "Tareas complejas")
    static let visual = Phrase("Tasks with an image", "Tareas con imagen")
    static let fallback = Phrase("Backup account", "Cuenta de respaldo")
    static let plannerModel = Phrase("The planner's own", "El mismo del planificador")
}

/// The other jobs the planner hands to a model of their own, and the account that covers a limit.
struct WorkCard: View {
    let strings: Strings
    let account: Account
    let policy: IntelligencePolicy
    let states: [Account: ConnectionState]
    let models: [PlannerModel]
    let save: (IntelligencePolicy) -> Void

    var body: some View {
        SettingsSection(strings(Words.work)) {
            SettingsCard {
                SettingsRow(strings(Words.complex), compact: true) {
                    select(Words.complex, options: modelOptions(role: .general), selection: policy.complexModel) {
                        pick(\.complexModel, $0)
                    }
                    .disabled(account != .key)
                }
                SettingsRow(strings(Words.visual), compact: true) {
                    select(Words.visual, options: modelOptions(role: .visionOnly), selection: policy.visualModel) {
                        pick(\.visualModel, $0)
                    }
                    .disabled(account != .key)
                }
                SettingsRow(strings(Words.fallback), compact: true, last: true) {
                    select(Words.fallback, options: fallbacks, selection: policy.fallback) {
                        pick(\.fallback, $0)
                    }
                }
            }
        }
    }

    private func select<Value: Hashable>(_ label: Phrase, options: [AccountSelect<Value>.Option],
                                        selection: Value, pick: @escaping (Value) -> Void) -> some View {
        AccountSelect(label: strings(label), options: options, selection: selection, select: pick)
    }

    private func modelOptions(role: ModelRole) -> [AccountSelect<String>.Option] {
        let menu = ModelMenu(models: models, role: role)
        let automatic = AccountSelect<String>.Option(value: "", title: strings(Words.plannerModel))

        return [automatic]
            + menu.recommended.map { option($0, in: menu) }
            + menu.others.map { option($0, in: menu) }
    }

    private func option(_ model: PlannerModel, in menu: ModelMenu) -> AccountSelect<String>.Option {
        let detail = menu.title(for: model, strings: strings, marksTextOnly: account.requiresKey)

        return AccountSelect<String>.Option(value: model.id, title: model.name, detail: detail)
    }

    private var fallbacks: [AccountSelect<Account>.Option] {
        let none = AccountSelect<Account>.Option(value: .none, title: strings.text(.none))

        return [none] + (Account.subscriptions + Account.gateways).compactMap { candidate in
            guard candidate != account,
                  states[candidate] == .connected || policy.fallback == candidate else { return nil }

            return AccountSelect<Account>.Option(value: candidate, title: strings.name(candidate))
        }
    }

    private func pick(_ field: WritableKeyPath<IntelligencePolicy, String>, _ value: String) {
        var updated = policy
        updated[keyPath: field] = value
        save(updated)
    }

    private func pick(_ field: WritableKeyPath<IntelligencePolicy, Account>, _ value: Account) {
        var updated = policy
        updated[keyPath: field] = value
        save(updated)
    }
}
