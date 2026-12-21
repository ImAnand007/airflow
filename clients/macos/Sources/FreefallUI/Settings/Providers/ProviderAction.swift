import Foundation
import FreefallProtocol

enum ProviderAction: Equatable {
    case activate(Account)
    case connection(Account)
    case key(Vendor)
    case model(Vendor)
    case local(Vendor)
}

enum ProviderMenuAction: Equatable {
    case chooseModel
    case replaceKey
    case disconnect
}

enum ProviderDecision {
    static let defaultModelAccounts: Set<String> = ["key", "vercel", "gemini", "anthropic", "compatible"]

    /// Whether the account is the one the planner is using now.
    static func isActive(_ account: Account, selectedPlanner: Account) -> Bool {
        guard selectedPlanner != .auto, selectedPlanner != .none else { return false }

        return ProviderDirectory.accountName(of: selectedPlanner.rawValue)
            == ProviderDirectory.accountName(of: account.rawValue)
    }

    /// The tile state of one subscription.
    static func subscriptionState(
        _ account: Account,
        connection: ConnectionState?,
        selectedPlanner: Account
    ) -> ProviderState {
        if isActive(account, selectedPlanner: selectedPlanner) { return .inUse }

        return isConnected(connection) ? .connected : .signIn
    }

    /// The tile state of one vendor, using the accounts update as its usability.
    static func vendorState(
        _ vendor: Vendor,
        isUsable: Bool,
        selectedPlanner: Account
    ) -> ProviderState {
        let account = ProviderDirectory.account(of: vendor)
        if isActive(account, selectedPlanner: selectedPlanner) { return .inUse }
        if vendor.local { return isUsable ? .chooseModel : .notOpen }
        if ProviderDirectory.isCompatible(vendor) && !isUsable { return .configure }

        return isUsable ? .keyStored : .noKey
    }

    /// What a click on one subscription does.
    static func subscriptionRoute(
        _ account: Account,
        connection: ConnectionState?,
        selectedPlanner: Account
    ) -> ProviderAction {
        if isActive(account, selectedPlanner: selectedPlanner) { return .connection(account) }
        if isConnected(connection) { return .activate(account) }

        return .connection(account)
    }

    /// What a click on one vendor does.
    static func vendorRoute(
        _ vendor: Vendor,
        isUsable: Bool,
        selectedPlanner: Account,
        rememberedModel: String?
    ) -> ProviderAction {
        if vendor.local { return .local(vendor) }

        let account = ProviderDirectory.account(of: vendor)
        if isActive(account, selectedPlanner: selectedPlanner) {
            return managementRoute(vendor, account: account)
        }
        guard isUsable else { return managementRoute(vendor, account: account) }
        if let remembered = rememberedAccount(vendor, model: rememberedModel) { return .activate(remembered) }
        if hasDefaultModel(vendor) { return .activate(account) }

        return .model(vendor)
    }

    /// How managing one vendor opens its setup sheet.
    static func managementRoute(_ vendor: Vendor, account: Account) -> ProviderAction {
        account.requiresKey ? .connection(account) : .key(vendor)
    }

    /// Whether a vendor uses its built-in default model or an external endpoint configuration.
    static func hasDefaultModel(_ vendor: Vendor) -> Bool {
        let known = VendorRegistry.vendor(named: vendor.name)
        let accountName = known?.account ?? vendor.name

        return defaultModelAccounts.contains(accountName) || defaultModelAccounts.contains(vendor.name)
    }

    /// The full account string for a remembered model id of one vendor.
    static func rememberedAccount(_ vendor: Vendor, model: String?) -> Account? {
        guard let model, isValidModelID(model) else { return nil }

        return Account("\(vendor.name):\(model)")
    }

    /// Whether a stored or chosen model id is safe to send as an account spec.
    static func isValidModelID(_ model: String) -> Bool {
        guard !model.isEmpty, model == model.trimmingCharacters(in: .whitespacesAndNewlines) else { return false }

        return !model.unicodeScalars.contains { scalar in
            scalar.properties.generalCategory == .control
        }
    }

    /// The management actions offered in a subscription context menu.
    static func subscriptionMenu(connection: ConnectionState?) -> [ProviderMenuAction] {
        isConnected(connection) ? [.disconnect] : []
    }

    /// The management actions offered in a vendor context menu.
    static func vendorMenu(_ vendor: Vendor, isUsable: Bool) -> [ProviderMenuAction] {
        if vendor.local { return [.chooseModel] }

        var actions: [ProviderMenuAction] = []
        if isUsable { actions.append(.chooseModel) }
        actions.append(.replaceKey)
        if isUsable { actions.append(.disconnect) }

        return actions
    }

    /// Whether a connection state counts as connected or usable.
    static func isConnected(_ state: ConnectionState?) -> Bool {
        state == .connected || state == .quota
    }
}

protocol ProviderModelPreferences: Sendable {
    func string(forKey key: String) -> String?
    func setString(_ value: String?, forKey key: String)
}

final class UserDefaultsProviderModelPreferences: ProviderModelPreferences, @unchecked Sendable {
    private let defaults: UserDefaults

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
    }

    func string(forKey key: String) -> String? {
        defaults.string(forKey: key)
    }

    func setString(_ value: String?, forKey key: String) {
        if let value {
            defaults.set(value, forKey: key)
            return
        }

        defaults.removeObject(forKey: key)
    }
}

/// Remembers the last explicitly selected model id of each remote vendor.
struct ProviderModelMemory: Sendable {
    private let preferences: any ProviderModelPreferences

    init(preferences: any ProviderModelPreferences = UserDefaultsProviderModelPreferences()) {
        self.preferences = preferences
    }

    /// The preferences key that holds one vendor's model id.
    static func key(forVendor vendorName: String) -> String {
        "providers.lastModel.\(canonicalVendorName(vendorName))"
    }

    /// Stores the model id only when the selection is a remote vendor's full model account.
    func remember(_ account: Account) {
        guard let selection = Self.parse(account) else { return }

        preferences.setString(selection.model, forKey: Self.key(forVendor: selection.vendor))
    }

    /// Returns the stored model id of one remote vendor after validating it.
    func modelID(for vendor: Vendor) -> String? {
        guard let known = VendorRegistry.vendor(named: vendor.name), !known.isLocal,
              let stored = preferences.string(forKey: Self.key(forVendor: vendor.name)),
              ProviderDecision.isValidModelID(stored) else { return nil }

        return stored
    }

    private static func parse(_ account: Account) -> (vendor: String, model: String)? {
        let parts = account.rawValue.split(separator: ":", maxSplits: 1, omittingEmptySubsequences: false)
        guard parts.count == 2 else { return nil }

        let vendorName = String(parts[0])
        let model = String(parts[1])
        guard let known = VendorRegistry.vendor(named: vendorName), !known.isLocal,
              ProviderDecision.isValidModelID(model) else { return nil }

        return (known.account, model)
    }

    private static func canonicalVendorName(_ vendorName: String) -> String {
        VendorRegistry.vendor(named: vendorName)?.account ?? vendorName
    }
}
