import AirflowProtocol

/// Reads the app's own product name, account and logo for a vendor the core reports.
enum ProviderDirectory {
    /// The product name shown for a vendor, as the design writes it.
    static func name(of vendor: Vendor, strings: Strings) -> String {
        if let wording = displayNames[vendor.name] { return strings(wording) }
        return VendorRegistry.vendor(named: vendor.name)?.label ?? strings.name(Account(vendor.name))
    }

    /// The account a vendor maps to, by its vendor name or its account name.
    static func account(of vendor: Vendor) -> Account {
        Account(VendorRegistry.vendor(named: vendor.name)?.account ?? vendor.name)
    }

    /// The account whose logo a vendor shows, or nil when it has none.
    static func logoAccount(of vendor: Vendor) -> Account? {
        let account = account(of: vendor)
        return account.logoName == nil && !account.isCompatibleProvider ? nil : account
    }

    /// The registry account of a name or a vendor:model spec.
    static func accountName(of name: String) -> String {
        let vendor = name.split(separator: ":", maxSplits: 1).first.map(String.init) ?? name
        return VendorRegistry.vendor(named: vendor)?.account ?? vendor
    }

    /// Whether a vendor is the catch-all that needs its own endpoint configured.
    static func isCompatible(_ vendor: Vendor) -> Bool {
        vendor.name == "compatible"
    }

    /// Whether the page offers a vendor with a key. The catch-all needs an address this app has no field for, so it
    /// shows only once the settings file holds one.
    static func isOffered(_ vendor: Vendor) -> Bool {
        !vendor.local && vendor.keyEnv != nil && (!isCompatible(vendor) || vendor.usable)
    }

    private static let displayNames: [String: Phrase] = [
        "vercel": Phrase("Vercel", "Vercel"),
        "mistral": Phrase("Mistral", "Mistral"),
        "together": Phrase("Together", "Together"),
        "fireworks": Phrase("Fireworks", "Fireworks"),
        "compatible": Phrase("Other compatible", "Otro compatible"),
        "local": Phrase("llama.cpp", "llama.cpp"),
    ]
}
