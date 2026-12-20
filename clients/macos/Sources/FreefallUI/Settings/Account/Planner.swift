import FreefallProtocol
import SwiftUI

private enum Words {
    static let saveFailed = Phrase("I couldn't save this on the Mac.", "No pude guardar esto en la Mac.")
}

private enum Presentation: Identifiable {
    case account(Account)
    case budget

    var id: String {
        switch self {
        case .account(let account): "account-\(account.rawValue)"
        case .budget: "budget"
        }
    }
}

/// The account page: the account that plans now, what it plans with and what the month costs.
struct Planner: View {
    let guide: Guide
    var storage: any UsageStorage = UsageDatabase()
    @Environment(\.snapshot) private var snapshot
    @State private var policy = IntelligencePolicy()
    @State private var states: [Account: ConnectionState] = [:]
    @State private var connections = AccountConnections(validatesOnSave: true)
    @State private var presented: Presentation?
    @State private var budget: UsageBudget?
    @State private var firstLine: Double?
    @State private var failed = false

    private var strings: Strings { guide.strings }
    private var active: Account { guide.selectedPlanner }

    var body: some View {
        VStack(alignment: .leading, spacing: SettingsDesign.pageGap) {
            AccountCard(guide: guide, account: active, state: states[active], model: modelName,
                        firstLineMilliseconds: firstLine, change: changeAccount)
            PlannerCard(strings: strings, account: active, policy: policy, save: save)
            WorkCard(strings: strings, account: active, policy: policy, states: states, save: save)
            BudgetCard(strings: strings, limitDollars: Double(policy.limitCents) / 100,
                       alertPercent: policy.alertPercent, spent: budget?.spent ?? 0,
                       warned: budget?.warned ?? false) { presented = .budget }
            if failed { SettingsNotice(strings(Words.saveFailed)) }
        }
        .task { await load() }
        .onChange(of: active) { _, account in reselect(account) }
        .sheet(item: $presented) { item in
            switch item {
            case .account(let account): connection(account)
            case .budget: budgetSheet
            }
        }
    }

    private var modelName: String {
        let menu = ModelMenu(models: active.menuModels, role: .general)

        return menu.model(id: policy.model)?.name ?? strings.intelligence(.automatic)
    }

    private func changeAccount() {
        let account = active == .none || active == .auto ? Account.key : active
        presented = .account(account)
    }

    @ViewBuilder private func connection(_ account: Account) -> some View {
        ConnectionSheet(strings: strings, account: account, connections: connections,
                        state: states[account] ?? .missing,
                        cancel: { cancelConnection(account) }) { status, use in
            finishConnection(account, status: status, use: use)
        }
    }

    private var budgetSheet: some View {
        BudgetSheet(strings: strings, policy: policy, save: { updated in
            presented = nil
            save(updated)
        }, cancel: { presented = nil })
    }

    private func cancelConnection(_ account: Account) {
        let summary = connections.summary(account.rawValue)
        if summary == .quota || summary == .connected { states[account] = summary }
        presented = nil
    }

    private func finishConnection(_ account: Account, status: ConnectionState, use: Bool) {
        states[account] = status
        if use {
            activate(account)
        } else if active == account || policy.primary == account {
            activate(.none)
        } else if policy.fallback == account {
            var updated = policy
            updated.fallback = .none
            save(updated)
        }
        presented = nil
    }

    private func activate(_ account: Account) {
        var updated = policy
        updated.select(account)
        save(updated)
    }

    private func reselect(_ account: Account) {
        guard policy.primary != account else { return }

        var updated = policy
        updated.select(account)
        policy = updated
    }

    private func save(_ updated: IntelligencePolicy) {
        do {
            try updated.save(to: IntelligencePolicy.location)
            policy = updated
            failed = false
        } catch {
            failed = true
            return
        }

        var changes = Changes(\.account, active)
        changes.cloud = active == .none ? .off : .auto
        Task { await guide.select(changes) }
    }

    private func load() async {
        guard !snapshot else { return }

        do {
            policy = try IntelligencePolicy.read(from: IntelligencePolicy.location)
            failed = false
        } catch {
            failed = true
        }
        reselect(active)
        for account in Account.gateways + Account.subscriptions {
            states[account] = state(of: account)
        }
        await readUsage()
    }

    private func state(of account: Account) -> ConnectionState {
        let summary = connections.summary(account.rawValue)
        guard account == active, summary != .quota else { return summary }

        return account.requiresKey && summary == .missing ? .unverified : .connected
    }

    private func readUsage() async {
        do {
            budget = try await storage.budget()
        } catch {
            budget = nil
        }
        firstLine = await firstLineLatency()
    }

    private func firstLineLatency() async -> Double? {
        guard !policy.model.isEmpty, let summary = try? await storage.read(.month) else { return nil }

        let provider = VendorRegistry.vendor(named: active.rawValue)?.name ?? active.rawValue
        let source = UsageSource(kind: .model, provider: provider, model: policy.model)

        return summary.groups[source]?.first.median
    }
}
