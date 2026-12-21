import Foundation
import FreefallProtocol

struct ProviderDisconnectRoute: Equatable {
    let changes: [Changes]
    let failure: ProviderDisconnectFailure?
}

enum ProviderDisconnect {
    /// Removes the account from the saved policy and routes the core update.
    static func route(account: Account, selectedPlanner: Account, policyAt url: URL) -> ProviderDisconnectRoute {
        var failure: ProviderDisconnectFailure?
        var removal = PlannerPolicyRemoval.none

        do {
            removal = try PlannerPolicy.removeConnection(account, at: url)
        } catch {
            failure = .policy
        }
        if ProviderDecision.isActive(account, selectedPlanner: selectedPlanner) {
            return ProviderDisconnectRoute(changes: [deselectChanges], failure: failure)
        }
        guard removal == .fallback else {
            return ProviderDisconnectRoute(changes: [], failure: failure)
        }

        return ProviderDisconnectRoute(changes: [resendChanges(selectedPlanner)], failure: failure)
    }

    static var deselectChanges: Changes {
        var changes = Changes(\.account, Account.none)
        changes.cloud = .off

        return changes
    }

    private static func resendChanges(_ account: Account) -> Changes {
        Changes(\.account, account)
    }
}
