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
        guard account.requiresKey else { return }
        usabilityOverrides[account.rawValue] = isUsable
    }

    /// Drops one explicit key override so the core's accounts answer stands again.
    package func clearVendorUsability(for account: Account) {
        usabilityOverrides[account.rawValue] = nil
    }
}
