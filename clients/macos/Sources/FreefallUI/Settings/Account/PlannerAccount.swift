import FreefallProtocol

private enum Words {
    static let providerDefault = Phrase("Provider default", "Predeterminado del proveedor")
}

struct PlannerLatencyRequest: Equatable {
    let account: Account
    let model: String
}

enum PlannerAccount {
    /// Whether the account is one IntelligencePolicy can save as its primary.
    static func isPolicyAccount(_ account: Account) -> Bool {
        Account.gateways.contains(account) || Account.subscriptions.contains(account) || account == .none
    }

    /// Whether the account names a vendor the registry knows, plain or with a model.
    static func isRegisteredVendorAccount(_ account: Account) -> Bool {
        guard let vendor = AccountVendor(account) else { return false }

        return VendorRegistry.vendor(named: vendor.vendor) != nil
    }

    /// The provider and model whose recorded latency belongs to the active account.
    static func latencyRequest(for active: Account, policy: IntelligencePolicy) -> PlannerLatencyRequest? {
        if isPolicyAccount(active) {
            guard !policy.model.isEmpty else { return nil }

            return PlannerLatencyRequest(account: active, model: policy.model)
        }
        guard let vendor = AccountVendor(active), let model = vendor.model,
              let known = VendorRegistry.vendor(named: vendor.vendor) else { return nil }

        return PlannerLatencyRequest(account: Account(known.name), model: model)
    }
}

/// The vendor and optional model named by an account outside the saved policy accounts.
struct AccountVendor: Equatable {
    let vendor: String
    let model: String?

    init?(_ account: Account) {
        guard !PlannerAccount.isPolicyAccount(account), account != .auto else { return nil }

        let parts = account.rawValue.split(separator: ":", maxSplits: 1, omittingEmptySubsequences: false)
        guard let first = parts.first, !first.isEmpty else { return nil }

        vendor = String(first)
        model = parts.count == 2 && !parts[1].isEmpty ? String(parts[1]) : nil
    }

    /// The vendor product name the providers page shows for this account.
    func title(vendors: [Vendor], strings: Strings) -> String {
        let registry = VendorRegistry.vendor(named: vendor)
        if let match = vendors.first(where: { registry?.isNamed($0.name) == true || $0.name == vendor }) {
            return ProviderDirectory.name(of: match, strings: strings)
        }

        return strings.name(Account(registry?.account ?? vendor))
    }

    /// The selected model, or the provider default when the account names no model.
    func modelLabel(strings: Strings) -> String {
        guard let model else { return strings(Words.providerDefault) }

        let account = VendorRegistry.vendor(named: vendor)?.account ?? vendor
        let known = ModelCatalog.shared.models(for: Account(account)).first { $0.id == model }?.name

        return known ?? model
    }
}
