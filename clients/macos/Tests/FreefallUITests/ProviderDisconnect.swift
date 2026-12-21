import Foundation
import FreefallProtocol
@testable import FreefallUI
import Testing

@Suite struct ProviderDisconnectTests {
    private func withTemporaryDirectory(_ check: (URL) throws -> Void) throws {
        let directory = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)

        defer { try? FileManager.default.removeItem(at: directory) }
        try check(directory)
    }

    private func savedPolicy(primary: Account, fallback: Account = .none) -> IntelligencePolicy {
        IntelligencePolicy(primary: primary, fallback: fallback, profile: "precise",
                           model: "deepseek/deepseek-v4.1-flash-1214:nitro",
                           limitCents: 500, alertPercent: 75)
    }

    @Test func disconnectProviderActivePrimaryDeselectsAndTurnsCloudOff() throws {
        try withTemporaryDirectory { directory in
            let url = directory.appending(path: "intelligence.json")
            try savedPolicy(primary: .key, fallback: .vercel).save(to: url)

            let route = ProviderDisconnect.route(account: .key, selectedPlanner: .key, policyAt: url)

            #expect(route.failure == nil)
            #expect(route.changes == [ProviderDisconnect.deselectChanges])
            #expect(route.changes.first?.cloud == .off)
            #expect(try IntelligencePolicy.read(from: url)
                == IntelligencePolicy(primary: .none, limitCents: 500, alertPercent: 75))
        }
    }

    @Test func disconnectProviderActiveDeselectsEvenWhenPolicyIsCorrupt() throws {
        try withTemporaryDirectory { directory in
            let url = directory.appending(path: "intelligence.json")
            let corrupt = Data("not json".utf8)
            try corrupt.write(to: url)

            let route = ProviderDisconnect.route(account: .key, selectedPlanner: .key, policyAt: url)

            #expect(route.failure == .policy)
            #expect(route.changes == [ProviderDisconnect.deselectChanges])
            #expect(try Data(contentsOf: url) == corrupt)
        }
    }

    @Test func disconnectProviderFallbackResendsCurrentAccountWithoutCloud() throws {
        try withTemporaryDirectory { directory in
            let url = directory.appending(path: "intelligence.json")
            let existing = savedPolicy(primary: .key, fallback: .vercel)
            try existing.save(to: url)

            let route = ProviderDisconnect.route(account: .vercel, selectedPlanner: .key, policyAt: url)

            #expect(route.failure == nil)
            #expect(route.changes == [Changes(\.account, .key)])
            #expect(route.changes.first?.cloud == nil)

            var expected = existing
            expected.fallback = .none
            #expect(try IntelligencePolicy.read(from: url) == expected)
        }
    }

    @Test func disconnectProviderUnrelatedAccountLeavesPolicyUntouchedAndSendsNoChanges() throws {
        try withTemporaryDirectory { directory in
            let url = directory.appending(path: "intelligence.json")
            try savedPolicy(primary: .key, fallback: .vercel).save(to: url)
            let before = try Data(contentsOf: url)

            let route = ProviderDisconnect.route(account: .gemini, selectedPlanner: .key, policyAt: url)

            #expect(route.failure == nil)
            #expect(route.changes.isEmpty)
            #expect(try Data(contentsOf: url) == before)
        }
    }

    @Test func disconnectProviderInactivePrimaryClearsSavedPolicyWithoutGuideChanges() throws {
        try withTemporaryDirectory { directory in
            let url = directory.appending(path: "intelligence.json")
            try savedPolicy(primary: .key, fallback: .vercel).save(to: url)

            let route = ProviderDisconnect.route(account: .key, selectedPlanner: .gemini, policyAt: url)

            #expect(route.failure == nil)
            #expect(route.changes.isEmpty)
            #expect(try IntelligencePolicy.read(from: url)
                == IntelligencePolicy(primary: .none, limitCents: 500, alertPercent: 75))
        }
    }

    @Test func disconnectProviderPolicyFailureCopyIsLocalized() {
        let english = Strings(language: "en")
        let spanish = Strings(language: "es-AR")
        let failure = ProviderDisconnectFailure.policy

        #expect(failure.text(english).localizedCaseInsensitiveContains("planner"))
        #expect(failure.text(english).localizedCaseInsensitiveContains("Account"))
        #expect(failure.text(spanish).localizedCaseInsensitiveContains("planificador"))
        #expect(failure.text(spanish).localizedCaseInsensitiveContains("Cuenta"))
        #expect(failure.text(english) != failure.text(spanish))
    }
}
