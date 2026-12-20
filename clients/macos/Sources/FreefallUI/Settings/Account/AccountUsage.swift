import FreefallProtocol

/// What the account page reads off the usage database.
struct AccountUsage: Sendable {
    var budget: UsageBudget?
    var firstLineMilliseconds: Double?

    /// Reads the month's budget and, when a model is chosen, how long it takes to start answering.
    static func read(account: Account, model: String, storage: any UsageStorage) async -> AccountUsage {
        let budget = try? await storage.budget()
        let firstLine = await firstLine(account: account, model: model, storage: storage)

        return AccountUsage(budget: budget, firstLineMilliseconds: firstLine)
    }

    /// The median time the chosen model takes to answer its first line, or nil when it has no record.
    static func firstLine(account: Account, model: String, storage: any UsageStorage) async -> Double? {
        guard !model.isEmpty, let summary = try? await storage.read(.month) else { return nil }

        let provider = VendorRegistry.vendor(named: account.rawValue)?.name ?? account.rawValue
        let source = UsageSource(kind: .model, provider: provider, model: model)

        return summary.groups[source]?.first.median
    }
}
