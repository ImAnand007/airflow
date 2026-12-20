import FreefallProtocol
import SwiftUI

private enum Words {
    static let readFailed = Phrase("I couldn't read what the planner uses on this Mac.",
                                   "No pude leer lo que usa el planificador en esta Mac.")
    static let saveFailed = Phrase("I couldn't save this on the Mac.", "No pude guardar esto en la Mac.")
}

private enum Failure {
    case read
    case save

    var text: Phrase {
        switch self {
        case .read: Words.readFailed
        case .save: Words.saveFailed
        }
    }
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
    var sample: AccountSample?
    @Environment(\.snapshot) private var snapshot
    @State private var policy: IntelligencePolicy
    @State private var states: [Account: ConnectionState]
    @State private var connections = AccountConnections(validatesOnSave: true)
    @State private var presented: Presentation?
    @State private var usage: AccountUsage
    @State private var failure: Failure?

    init(guide: Guide, storage: any UsageStorage = UsageDatabase(), sample: AccountSample? = nil) {
        self.guide = guide
        self.storage = storage
        self.sample = sample
        _policy = State(initialValue: sample?.policy ?? IntelligencePolicy())
        _states = State(initialValue: sample?.states ?? [:])
        _usage = State(initialValue: sample?.usage ?? AccountUsage())
    }

    private var strings: Strings { guide.strings }
    private var active: Account { guide.selectedPlanner }
    private var models: [PlannerModel] {
        if let sample, !sample.models.isEmpty { return sample.plannerModels }

        return active.menuModels
    }

    var body: some View {
        VStack(alignment: .leading, spacing: SettingsDesign.pageGap) {
            AccountCard(guide: guide, account: active, state: states[active], model: modelName,
                        firstLineMilliseconds: usage.firstLineMilliseconds, change: changeAccount)
            PlannerCard(strings: strings, account: active, policy: policy, models: models, save: save)
            WorkCard(strings: strings, account: active, policy: policy, states: states, models: models, save: save)
            BudgetCard(strings: strings, limitDollars: Double(policy.limitCents) / 100,
                       alertPercent: policy.alertPercent, spent: usage.budget?.spent ?? 0,
                       warned: usage.budget?.warned ?? false) { presented = .budget }
            if let failure { SettingsNotice(strings(failure.text)) }
        }
        .task { await load() }
        .onChange(of: active) { _, account in reselect(account) }
        .onChange(of: policy.model) { _, _ in Task { await readFirstLine() } }
        .sheet(item: $presented) { item in
            switch item {
            case .account(let account): connection(account)
            case .budget: budgetSheet
            }
        }
    }

    private var modelName: String {
        let menu = ModelMenu(models: models, role: .general)

        return menu.model(id: policy.model)?.name ?? strings.intelligence(.automatic)
    }

    private func changeAccount() {
        let account = active == Account.none || active == Account.auto ? Account.key : active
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
            activate(Account.none)
        } else if policy.fallback == account {
            var updated = policy
            updated.fallback = Account.none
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
            failure = nil
        } catch {
            failure = .save
            return
        }

        var changes = Changes(\.account, active)
        changes.cloud = active == Account.none ? .off : .auto
        Task { await guide.select(changes) }
    }

    private func load() async {
        guard !snapshot else { return }

        do {
            policy = try IntelligencePolicy.read(from: IntelligencePolicy.location)
            failure = nil
        } catch {
            failure = .read
        }
        reselect(active)
        for account in Account.gateways + Account.subscriptions {
            states[account] = state(of: account)
        }
        usage.budget = await AccountUsage.readBudget(storage)
    }

    private func readFirstLine() async {
        guard !snapshot else { return }

        usage.firstLineMilliseconds = await AccountUsage.firstLine(account: active, model: policy.model,
                                                                   storage: storage)
    }

    private func state(of account: Account) -> ConnectionState {
        let summary = connections.summary(account.rawValue)
        guard account == active, summary != .quota else { return summary }

        return account.requiresKey && summary == .missing ? .unverified : .connected
    }
}
