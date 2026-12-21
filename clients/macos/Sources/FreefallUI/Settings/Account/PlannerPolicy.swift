import Foundation
import FreefallProtocol

enum PlannerPolicySaveResult: Equatable {
    case saved, readFailed, saveFailed
}

enum PlannerPolicyRemoval: Equatable {
    case none, primary, fallback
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

    /// Clears a disconnected account from the saved policy without touching an unrelated file.
    @discardableResult
    static func removeConnection(_ account: Account, at url: URL) throws -> PlannerPolicyRemoval {
        guard FileManager.default.fileExists(atPath: url.path) else { return .none }

        let existing = try IntelligencePolicy.read(from: url)
        guard existing.primary == account || existing.fallback == account else { return .none }

        var updated = existing
        let removal: PlannerPolicyRemoval
        if updated.primary == account {
            updated.select(.none)
            removal = .primary
        } else {
            updated.fallback = .none
            removal = .fallback
        }
        guard updated != existing else { return .none }

        try updated.save(to: url)

        return removal
    }

    /// The account change a policy save sends to the core, only for supported or registered accounts.
    static func guideChanges(for active: Account) -> Changes? {
        guard PlannerAccount.isPolicyAccount(active) || PlannerAccount.isRegisteredVendorAccount(active) else {
            return nil
        }

        var changes = Changes(\.account, active)
        changes.cloud = active == .none ? .off : .auto

        return changes
    }
}
