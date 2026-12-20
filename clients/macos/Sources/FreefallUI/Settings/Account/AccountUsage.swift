import FreefallProtocol

/// What the account page reads off the usage database.
struct AccountUsage: Sendable {
    var budget: UsageBudget?
    var firstLineMilliseconds: Double?

    /// Reads the month's budget, or nil when the limit is off or the database could not be read.
    static func readBudget(_ storage: any UsageStorage) async -> UsageBudget? {
        try? await storage.budget()
    }

    /// The median time the chosen model takes to answer its first line, or nil when it has no record.
    static func firstLine(account: Account, model: String, storage: any UsageStorage) async -> Double? {
        guard !model.isEmpty, let summary = try? await storage.read(.month) else { return nil }

        let provider = VendorRegistry.vendor(named: account.rawValue)?.name ?? account.rawValue
        let source = UsageSource(kind: .model, provider: provider, model: model)

        return summary.groups[source]?.first.median
    }
}
