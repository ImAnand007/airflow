import FreefallProtocol

extension Guide {
    /// The planner the panel names in one row: the account, and the model when one is chosen.
    var plannerTitle: String {
        let account = selectedPlanner
        guard let colon = account.rawValue.firstIndex(of: ":"),
              let vendor = VendorRegistry.vendor(named: String(account.rawValue[..<colon])) else {
            return accountTitle(account)
        }
        let model = String(account.rawValue[account.rawValue.index(after: colon)...])
        guard !model.isEmpty else { return vendor.label }

        return vendor.label + " · " + shortModel(model, account: vendor.account)
    }

    /// The catalog name without the version and the build, so the row holds the family and the variant.
    private func shortModel(_ model: String, account: String) -> String {
        guard let name = ModelCatalog.shared.models(for: Account(account)).first(where: { $0.id == model })?.name
        else { return model }

        let kept = name.split(separator: " ").filter { !isVersionOrBuild($0) }
        return kept.isEmpty ? name : kept.joined(separator: " ")
    }

    private func isVersionOrBuild(_ word: Substring) -> Bool {
        guard word.contains(where: \.isNumber) else { return false }

        let letters = word.filter(\.isLetter)
        return letters.isEmpty || letters.lowercased() == "v"
    }
}
