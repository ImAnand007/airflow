import Foundation
import FreefallProtocol

enum PlannerPolicySaveResult: Equatable {
    case saved, readFailed, saveFailed
}

enum PlannerPolicy {
    /// Reads the saved policy, or nil when the file cannot be read or validated.
    static func load(from url: URL) -> IntelligencePolicy? {
        try? IntelligencePolicy.read(from: url)
    }

    /// Aligns the policy with a supported account without touching unsupported raw specs.
    static func aligned(_ policy: IntelligencePolicy, to active: Account) -> IntelligencePolicy {
        guard PlannerAccount.isPolicyAccount(active), policy.primary != active else { return policy }

        var updated = policy
        updated.select(active)

        return updated
    }

    /// Saves a policy only after a successful read, so a read failure never overwrites the file.
    static func save(_ updated: IntelligencePolicy, to url: URL,
                     isLoaded: Bool) -> PlannerPolicySaveResult {
        guard isLoaded else { return .readFailed }

        do {
            try updated.save(to: url)
            return .saved
        } catch {
            return .saveFailed
        }
    }

    /// The account change a policy save sends to the core, only for supported accounts.
    static func guideChanges(for active: Account) -> Changes? {
        guard PlannerAccount.isPolicyAccount(active) else { return nil }

        var changes = Changes(\.account, active)
        changes.cloud = active == .none ? .off : .auto

        return changes
    }
}
