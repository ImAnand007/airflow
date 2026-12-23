import AirflowProtocol
import SwiftUI

/// The three groups of the providers page: subscriptions, API keys and local servers.
struct ProvidersContent: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    @State private var connections: AccountConnections
    @State private var states: [String: ConnectionState] = [:]
    @State private var presentation: ProviderPresentation?
    @State private var pendingDisconnect: Account?
    @State private var failure: ProviderDisconnectFailure?
    private let modelMemory = ProviderModelMemory()

    init(guide: Guide, presentation: ProviderPresentation? = nil,
         connections: AccountConnections = AccountConnections(validatesOnSave: true)) {
        self.guide = guide
        _connections = State(initialValue: connections)
        _presentation = State(initialValue: presentation)
    }

    private var strings: Strings { guide.strings }
    private var subscriptionAccounts: [Account] { [.claude, .chatgpt] }
    private var remoteVendors: [Vendor] { guide.vendors.filter(ProviderDirectory.isOffered) }
    private var localVendors: [Vendor] { guide.vendors.filter(\.local) }

    var body: some View {
        VStack(alignment: .leading, spacing: Metrics.groupGap) {
            subscriptionGroup
            keysGroup
            localGroup
            footer
            if let failure { SettingsNotice(failure.text(strings)) }
        }
        .task { load() }
        .onChange(of: guide.vendors) { _, _ in accountsChanged() }
        .sheet(item: $presentation) { item in
            switch item {
            case .connection(let account): connectionSheet(account)
            case .models(let vendor):
                LocalModelSheet(guide: guide, vendor: vendor,
                                select: { account in select(account) },
                                dismiss: { presentation = nil })
            }
        }
        .confirmationDialog(strings.intelligence(.disconnect), isPresented: isConfirmingDisconnect) {
            Button(strings.intelligence(.disconnect), role: .destructive) { confirmDisconnect() }
        }
    }

    private var subscriptionGroup: some View {
        SettingsSection(strings.intelligence(.session)) {
            LazyVGrid(columns: grid(Metrics.subscriptionColumns), spacing: Metrics.gridGap) {
                ForEach(subscriptionAccounts, id: \.self) { account in
                    ProviderTile(strings: strings, account: account, name: subscriptionTitle(account),
                                 state: subscriptionState(account),
                                 action: { click(account) })
                        .disabled(guide.isCoreLost)
                        .contextMenu { subscriptionMenu(account) }
                }
            }
        }
    }

    private var keysGroup: some View {
        SettingsSection(strings(Wording.apiKeys)) {
            LazyVGrid(columns: grid(Metrics.keyColumns), spacing: Metrics.gridGap) {
                ForEach(remoteVendors) { vendor in
                    ProviderTile(strings: strings, account: ProviderDirectory.account(of: vendor),
                                 name: ProviderDirectory.name(of: vendor, strings: strings),
                                 state: state(of: vendor), action: { click(vendor) })
                        .disabled(guide.isCoreLost)
                        .contextMenu { vendorMenu(vendor) }
                }
            }
        }
    }

    private var localGroup: some View {
        SettingsSection(strings(Wording.localServers)) {
            LazyVGrid(columns: grid(Metrics.localColumns), spacing: Metrics.gridGap) {
                ForEach(localVendors) { vendor in
                    ProviderTile(strings: strings, account: ProviderDirectory.account(of: vendor),
                                 name: ProviderDirectory.name(of: vendor, strings: strings),
                                 state: state(of: vendor), action: { click(vendor) })
                        .disabled(guide.isCoreLost)
                        .contextMenu { vendorMenu(vendor) }
                }
            }
        }
    }

    private var footer: some View {
        FlowText(strings(Wording.footer), size: Metrics.footerSize)
            .foregroundStyle(Palette(scheme).muted)
            .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func grid(_ count: Int) -> [GridItem] {
        Array(repeating: GridItem(.flexible(), spacing: Metrics.gridGap), count: count)
    }

    private func subscriptionTitle(_ account: Account) -> String {
        account == .claude ? strings.copy(.claude) : strings.copy(.chatGPT)
    }

    private func subscriptionState(_ account: Account) -> ProviderState {
        ProviderDecision.subscriptionState(account, connection: connectionState(account),
                                           selectedPlanner: guide.selectedPlanner)
    }

    private func connectionState(_ account: Account) -> ConnectionState? {
        if hasSample { return ProviderSamples.connections[account.rawValue] }
        return states[account.rawValue]
    }

    private func state(of vendor: Vendor) -> ProviderState {
        ProviderDecision.vendorState(vendor, isUsable: vendor.usable,
                                     selectedPlanner: guide.selectedPlanner)
    }

    private func click(_ account: Account) {
        perform(ProviderDecision.subscriptionRoute(account, connection: connectionState(account),
                                                   selectedPlanner: guide.selectedPlanner))
    }

    private func click(_ vendor: Vendor) {
        perform(ProviderDecision.vendorRoute(vendor, isUsable: vendor.usable,
                                             selectedPlanner: guide.selectedPlanner,
                                             rememberedModel: modelMemory.modelID(for: vendor)))
    }

    private func perform(_ action: ProviderAction) {
        failure = nil
        switch action {
        case .activate(let account): select(account)
        case .connection(let account): presentation = .connection(account)
        case .models(let vendor): presentation = .models(vendor)
        }
    }

    @ViewBuilder private func subscriptionMenu(_ account: Account) -> some View {
        if ProviderDecision.subscriptionMenu(connection: connectionState(account)).contains(.disconnect) {
            Button(strings.intelligence(.disconnect), role: .destructive) { pendingDisconnect = account }
        }
    }

    @ViewBuilder private func vendorMenu(_ vendor: Vendor) -> some View {
        let actions = ProviderDecision.vendorMenu(vendor, isUsable: vendor.usable)
        let account = ProviderDirectory.account(of: vendor)

        if actions.contains(.chooseModel) {
            Button(ProviderState.chooseModel.text(strings)) {
                presentation = .models(vendor)
            }.disabled(guide.isCoreLost)
        }
        if actions.contains(.replaceKey) {
            Button(strings.intelligence(vendor.usable ? .replace : .connect)) {
                perform(.connection(account))
            }.disabled(guide.isCoreLost)
        }
        if actions.contains(.disconnect) {
            Button(strings.intelligence(.disconnect), role: .destructive) { pendingDisconnect = account }
        }
    }

    private func connectionSheet(_ account: Account) -> some View {
        ConnectionSheet(strings: strings, account: account, connections: connections,
                        state: sheetState(of: account),
                        canUse: !guide.isCoreLost,
                        cancel: {
            let summary = connections.summary(account.rawValue)
            let previous = states[account.rawValue]
            states[account.rawValue] = summary
            if ProviderDecision.didSavedStateChange(from: previous, to: summary) {
                updateKeyUsability(account, state: summary)
            }
            presentation = nil
        }, complete: { state, use in
            states[account.rawValue] = state
            updateKeyUsability(account, state: state)
            presentation = nil
            if use {
                self.use(account)
            } else {
                guide.setVendorUsability(false, for: account)
                removeDisconnectedAccount(account)
            }
        })
    }

    /// Puts a verified account to use; one without a model of its own asks for it right away.
    private func use(_ account: Account) {
        guard let vendor = guide.vendors.first(where: { ProviderDirectory.account(of: $0) == account }) else {
            return select(account)
        }
        perform(ProviderDecision.useRoute(vendor, rememberedModel: modelMemory.modelID(for: vendor)))
    }

    /// What the sheet opens with; a key the core has and this page never saved counts as stored.
    private func sheetState(of account: Account) -> ConnectionState {
        let saved = states[account.rawValue] ?? connections.summary(account.rawValue)
        let isStored = guide.vendors.contains { ProviderDirectory.account(of: $0) == account && $0.usable }

        return saved == .missing && account.requiresKey && isStored ? .unverified : saved
    }

    private func updateKeyUsability(_ account: Account, state: ConnectionState) {
        guard account.requiresKey else { return }

        let isStored = ProviderDecision.isConnected(state) || state == .unverified
        guide.setVendorUsability(isStored, for: account)
    }

    private var isConfirmingDisconnect: Binding<Bool> {
        Binding(get: { pendingDisconnect != nil }, set: { if !$0 { pendingDisconnect = nil } })
    }

    private func confirmDisconnect() {
        guard let account = pendingDisconnect else { return }
        pendingDisconnect = nil
        disconnect(account)
    }

    private func disconnect(_ account: Account) {
        failure = nil
        Task {
            do {
                try await connections.disconnect(account.rawValue)
            } catch {
                failure = ProviderDisconnectFailure(error)
                return
            }
            states[account.rawValue] = connections.summary(account.rawValue)
            guide.setVendorUsability(false, for: account)
            removeDisconnectedAccount(account)
        }
    }

    private func removeDisconnectedAccount(_ account: Account) {
        let route = ProviderDisconnect.route(account: account, selectedPlanner: guide.selectedPlanner,
                                             policyAt: IntelligencePolicy.location)
        failure = route.failure
        Task {
            for changes in route.changes { await guide.select(changes) }
        }
    }

    private func select(_ account: Account) {
        modelMemory.remember(account)
        var changes = Changes(\.account, account)
        changes.cloud = .auto
        Task { await guide.select(changes) }
    }

    private func load() {
        guard !hasSample else { return }
        for account in Account.subscriptions + Account.gateways {
            states[account.rawValue] = connections.summary(account.rawValue)
        }
    }

    private func accountsChanged() {
        load()
    }

    private var hasSample: Bool { !ProviderSamples.connections.isEmpty }
}

private enum Wording {
    static let apiKeys = Phrase("API keys", "Claves de API")
    static let localServers = Phrase("Run on this Mac, no key", "Corren en esta Mac, sin clave")
    static let footer = Phrase(
        "Tap a provider to use it or set it up. Right-click to manage its key or model. "
            + "Keys stay in the Mac Keychain.",
        "Tocá un proveedor para usarlo o configurarlo. Con clic derecho gestionás su clave o modelo. "
            + "Las claves quedan en el llavero de la Mac."
    )
}

private enum Metrics {
    static let groupGap: CGFloat = SettingsDesign.pageGap
    static let gridGap: CGFloat = 8
    static let subscriptionColumns = 2
    static let keyColumns = 3
    static let localColumns = 2
    static let footerSize: CGFloat = 12.5
}
