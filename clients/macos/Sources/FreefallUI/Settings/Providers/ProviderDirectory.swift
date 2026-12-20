import FreefallProtocol

/// Reads the app's own product name, account and logo for a vendor the core reports.
enum ProviderDirectory {
    static func name(of vendor: Vendor, strings: Strings) -> String {
        VendorRegistry.vendor(named: vendor.name)?.label ?? strings.name(Account(vendor.name))
    }

    static func account(of vendor: Vendor) -> Account {
        Account(VendorRegistry.vendor(named: vendor.name)?.account ?? vendor.name)
    }

    static func logoAccount(of vendor: Vendor) -> Account? {
        let account = account(of: vendor)
        return account.logoName == nil ? nil : account
    }

    static func accountName(of name: String) -> String {
        let vendor = name.split(separator: ":", maxSplits: 1).first.map(String.init) ?? name
        return VendorRegistry.vendor(named: vendor)?.account ?? vendor
    }

    static func isCompatible(_ vendor: Vendor) -> Bool {
        vendor.name == "compatible"
    }
}
