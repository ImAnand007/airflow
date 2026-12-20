import FreefallProtocol
import SwiftUI

struct Planner: View {
    let guide: Guide
    @Environment(\.snapshot) private var snapshot
    @State private var selection: Account?
    @State private var states: [Account: ConnectionState] = [:]
    @State private var policy = IntelligencePolicy()
    @State private var choosing = false
    @State private var failed = false
    @State private var connections = AccountConnections(validatesOnSave: true)
    private var strings: Strings { guide.strings }
    private var active: Account { guide.selectedPlanner }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Design.Space.group) {
                local
                if choosing {
                    Text(strings.intelligence(.pick)).foregroundStyle(.secondary)
                }
                accounts(.session, Account.subscriptions)
                accounts(.services, Account.gateways)
                if !guide.vendors.isEmpty {
                    Divider()
                    Vendors(guide: guide)
                }
                ConversationPicker(guide: guide)
                if failed { Text(strings.intelligence(.failed)).foregroundStyle(.red) }
                if active != .none && active != .auto {
                    Divider()
                    AdvancedOptions(strings: strings, active: active, states: states, saved: policy) { changes in
                        save(changes, account: active)
                    }.id(active)
                }
                if policy.limitCents > 0 { BudgetNotice(strings: strings).id([policy.limitCents, policy.alertPercent]) }
                Text(strings.copy(.cloudHint)).figtree(Design.TypeSize.caption).foregroundStyle(.secondary)
            }
            .padding(.trailing, Design.Space.actions)
        }
        .task {
            guard !snapshot else { return }
            do { policy = try IntelligencePolicy.read(from: IntelligencePolicy.location) } catch { failed = true }
            for account in Account.gateways + Account.subscriptions {
                let summary = connections.summary(account.rawValue)
                if account != active || summary == .quota { states[account] = summary }
                else { states[account] = account.requiresKey && summary == .missing ? .unverified : .connected }
            }
        }
        .sheet(item: Binding(get: { selection.map(AccountSelection.init) }, set: { selection = $0?.id })) { choice in
            let account = choice.id
            ConnectionSheet(strings: strings, account: account, connections: connections,
                            state: states[account] ?? .missing, cancel: {
                let summary = connections.summary(account.rawValue)
                if summary == .quota || summary == .connected { states[account] = summary }
                selection = nil
            }) { status, use in
                states[account] = status
                if use { activate(account) }
                else if active == account || policy.primary == account { activate(.none) }
                else if policy.fallback == account {
                    var updated = policy
                    updated.fallback = .none
                    save(updated, account: active)
                }
                selection = nil
            }
        }
    }

    private var local: some View {
        HStack {
            Image(systemName: "desktopcomputer").frame(width: 24)
            Text(strings.intelligence(.local)).figtree(Design.TypeSize.body, .medium)
            Spacer()
            Toggle(strings.intelligence(.local), isOn: Binding(
                get: { active == .none && !choosing },
                set: { setLocal($0) }
            )).labelsHidden().toggleStyle(.switch).tint(Design.accent)
        }
    }

    private func setLocal(_ local: Bool) {
        choosing = false
        if local {
            save(policy, account: .none)
        } else if let previous = policy.resumable(in: states) {
            activate(previous)
        } else {
            choosing = true
        }
    }

    private func accounts(_ title: IntelligenceLabel, _ accounts: [Account]) -> some View {
        VStack(alignment: .leading, spacing: Design.Space.compact) {
            Text(strings.intelligence(title)).figtree(Design.TypeSize.caption, .semibold).foregroundStyle(.secondary)
            ForEach(accounts, id: \.self) { account in
                let state = states[account]
                let selected = account == active
                Button { selection = account } label: {
                    HStack(spacing: Design.Space.inline) {
                        Image(systemName: selected ? "checkmark.circle.fill" : "circle")
                            .foregroundStyle(selected ? Design.accent : Color.secondary)
                        ProviderLogo(account: account)
                        Text(strings.name(account)).figtree(Design.TypeSize.body, .semibold)
                        if !account.program.isEmpty {
                            Text(account.program).figtree(Design.TypeSize.caption).foregroundStyle(.secondary)
                        }
                        Spacer()
                        Text(selected && state != .quota ? strings.intelligence(.active) :
                                strings.connection(state, account: account))
                            .figtree(Design.TypeSize.caption).foregroundStyle(.secondary)
                        Image(systemName: "chevron.right").font(.caption)
                    }
                    .padding(.horizontal, Design.Space.group).frame(height: Design.compactButton)
                    .background((selected ? Design.accent : Color.primary).opacity(selected ? 0.12 : 0.045),
                                in: RoundedRectangle(cornerRadius: Design.fieldRadius))
                    .contentShape(Rectangle())
                }.buttonStyle(.plain)
            }
        }
    }

    private func activate(_ account: Account) {
        choosing = false
        var updated = policy
        updated.select(account)
        save(updated, account: account)
    }

    private func save(_ updated: IntelligencePolicy, account: Account) {
        do {
            try updated.save(to: IntelligencePolicy.location)
            policy = updated
            failed = false
        } catch {
            failed = true
            guard account == .none else { return }
        }
        var changes = Changes(\.account, account)
        changes.cloud = account == .none ? .off : .auto
        Task { await guide.select(changes) }
    }
}

private struct AccountSelection: Identifiable {
    let id: Account
}
