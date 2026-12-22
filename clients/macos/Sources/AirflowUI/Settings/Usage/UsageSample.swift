import Foundation

/// The usage database answer the offline renderer draws, set only by the snapshot plate.
@MainActor
package enum UsageSample {
    package static var numbers: UsageNumbers?
}

/// The measurements of one period in the units the database stores.
package struct UsageNumbers: Sendable {
    package let commands: Int
    package let firstActionMilliseconds: Double
    package let cloudTaskMilliseconds: Double
    package let spend: Double
    package let rules: Int
    package let local: Int
    package let cloud: Int

    /// Names every measurement of the state the design draws.
    package init(commands: Int, firstActionMilliseconds: Double, cloudTaskMilliseconds: Double,
                 spend: Double, rules: Int, local: Int, cloud: Int) {
        self.commands = commands
        self.firstActionMilliseconds = firstActionMilliseconds
        self.cloudTaskMilliseconds = cloudTaskMilliseconds
        self.spend = spend
        self.rules = rules
        self.local = local
        self.cloud = cloud
    }

    /// The summary the page reads, built the way the database builds one.
    var summary: UsageSummary {
        var summary = UsageSummary()
        summary.commands = commandTotals()
        summary.commands.finish()
        summary.groups[source(.rules)] = routeTotals(rules, of: .rules)
        summary.groups[source(.local)] = routeTotals(local, of: .local)
        summary.groups[source(.cloud)] = routeTotals(cloud, of: .cloud, duration: cloudTaskMilliseconds)
        summary.charges.include(spend)
        return summary
    }

    private func source(_ route: UsageRoute) -> UsageSource {
        UsageSource(kind: .command, provider: route.rawValue, model: "")
    }

    private func commandTotals() -> UsageTotals {
        var totals = UsageTotals()
        for _ in 0..<commands {
            var event = UsageEvent(date: .distantPast, source: source(.rules), outcome: .ok)
            event.first = firstActionMilliseconds
            totals.include(event)
        }
        return totals
    }

    private func routeTotals(_ count: Int, of route: UsageRoute, duration: Double? = nil) -> UsageTotals {
        var totals = UsageTotals()
        for _ in 0..<count {
            var event = UsageEvent(date: .distantPast, source: source(route), outcome: .ok)
            event.duration = duration
            totals.include(event)
        }
        totals.finish()
        return totals
    }
}
