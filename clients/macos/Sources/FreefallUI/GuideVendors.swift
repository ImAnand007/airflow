import FreefallCore
import FreefallProtocol

extension Guide {
    /// Every planner vendor the core reports, with explicit local key changes applied.
    package var vendors: [Vendor] {
        let reported = status.capabilities?.accounts.vendors ?? []
        guard !usabilityOverrides.isEmpty else { return reported }

        return reported.map { vendor in
            let account = VendorRegistry.vendor(named: vendor.name)?.account ?? vendor.name
            guard let usability = usabilityOverrides[account] else { return vendor }
            return vendor.withUsability(usability)
        }
    }

    /// Applies an explicit key save or disconnect until the core sends new accounts.
    package func setVendorUsability(_ isUsable: Bool, for account: Account) {
        guard canSetVendorUsability(isUsable, for: account) else { return }
        usabilityOverrides[accountName(for: account)] = isUsable
    }

    /// Drops one explicit key override so the core's accounts answer stands again.
    package func clearVendorUsability(for account: Account) {
        usabilityOverrides[accountName(for: account)] = nil
    }

    private func canSetVendorUsability(_ isUsable: Bool, for account: Account) -> Bool {
        if isUsable { return account.requiresKey }
        return isKeyVendor(account)
    }

    private func isKeyVendor(_ account: Account) -> Bool {
        guard account != .claude, account != .chatgpt else { return false }
        if let known = VendorRegistry.vendor(named: account.rawValue) {
            return known.keyEnv != nil && !known.isLocal
        }

        let reported = status.capabilities?.accounts.vendors ?? []
        return reported.contains { vendor in
            guard accountName(for: Account(vendor.name)) == account.rawValue else { return false }
            return vendor.keyEnv != nil && !vendor.local
        }
    }

    private func accountName(for account: Account) -> String {
        VendorRegistry.vendor(named: account.rawValue)?.account ?? account.rawValue
    }
}
