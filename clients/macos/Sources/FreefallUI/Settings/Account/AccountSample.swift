import FreefallProtocol

/// One model the offline renderer offers the account page.
package struct AccountSampleModel: Sendable {
    package let id: String
    package let name: String
    package let recommendation: String
    package let vision: Bool

    package init(id: String, name: String, recommendation: String = "", vision: Bool = true) {
        self.id = id
        self.name = name
        self.recommendation = recommendation
        self.vision = vision
    }
}

/// The planner state a snapshot cannot read from the Mac: its policy, its connection and the month.
package struct AccountSample: Sendable {
    package var account = Account.key
    package var connection: ConnectionState = .connected
    package var model = ""
    package var complexModel = ""
    package var visualModel = ""
    package var priority = "balanced"
    package var recover = true
    package var fallback = Account.none
    package var limitDollars = 0.0
    package var alertPercent = 80
    package var spentDollars = 0.0
    package var firstLineSeconds: Double?
    package var models: [AccountSampleModel] = []

    package init() {}

    var policy: IntelligencePolicy {
        var value = IntelligencePolicy()
        value.primary = account
        value.fallback = fallback
        value.profile = priority
        value.model = model
        value.complexModel = complexModel
        value.visualModel = visualModel
        value.allowRecovery = recover
        value.limitCents = Int((limitDollars * 100).rounded())
        value.alertPercent = alertPercent
        return value
    }

    var states: [Account: ConnectionState] { [account: connection] }

    var usage: AccountUsage {
        var value = AccountUsage()
        value.firstLineMilliseconds = firstLineSeconds.map { $0 * 1_000 }
        if limitDollars > 0 {
            value.budget = UsageBudget(limit: limitDollars, threshold: Double(alertPercent) / 100, spent: spentDollars)
        }
        return value
    }

    var plannerModels: [PlannerModel] { models.map(PlannerModel.init) }
}

extension PlannerModel {
    init(_ sample: AccountSampleModel) {
        self.init(id: sample.id, name: sample.name, recommendation: sample.recommendation, vision: sample.vision)
    }
}
