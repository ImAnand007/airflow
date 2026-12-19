import Foundation
import FreefallCore
import FreefallProtocol
@testable import FreefallUI
import Testing

@Test func switchingAccountsClearsBackupConsentAndModelButKeepsBudget() throws {
    var policy = IntelligencePolicy(primary: .gemini, fallback: .vercel, profile: "precise",
                                    model: "gemini-3.5-flash", limitCents: 500)
    policy.select(.key)
    #expect(policy.primary == .key)
    #expect(policy.fallback == .none)
    #expect(policy.model.isEmpty)
    #expect(policy.profile == "balanced")
    #expect(policy.limitCents == 500)
    let encoded = try JSONEncoder().encode(policy)
    let fields = try #require(JSONSerialization.jsonObject(with: encoded) as? [String: Any])
    #expect(Set(fields.keys) == ["primary", "fallback", "profile", "model", "limit_cents", "alert_percent",
                                 "complex_model", "visual_model", "recovery_model", "adaptive", "reasoning",
                                 "allow_recovery", "latency_routing"])
}

@Test func guiOverridesCannotChangeAccountOrChargeTheShell() {
    let names = ["GEMINI_API_KEY", "OPENROUTER_API_KEY", "AI_GATEWAY_API_KEY", "ANTHROPIC_AUTH_TOKEN",
                 "OPENAI_API_KEY", "FREEFALL_CLOUD", "CHE_CLOUD", "FREEFALL_BRAIN", "FREEFALL_PLANNER", "CHE_PLANNER"]
    let inherited = Dictionary(uniqueKeysWithValues: names.map { ($0, "ambient") })
    let environment = CoreLocator.childEnvironment(inherited, home: URL(filePath: "/fake"))
    #expect(environment["FREEFALL_REQUIRE_ACCOUNT_CHOICE"] == "1")
    #expect(names.allSatisfy { environment[$0] == nil })
}

@Test func apiAccountsEncodeOnlyTheNameAndMode() throws {
    for account in Account.gateways {
        var change = Changes(\.account, account)
        change.cloud = .auto
        let encoded = try JSONEncoder().encode(change)
        let fields = try #require(JSONSerialization.jsonObject(with: encoded) as? [String: String])
        #expect(fields == ["account": account.rawValue, "cloud": "auto"])
    }
}

@Test func legacyAccountsRetainLimitsAndResetRoutingOnAccountChange() throws {
    let legacy = """
        {"primary":"key","fallback":"none","profile":"balanced","model":"","limit_cents":700,"alert_percent":75}
        """
    var policy = try JSONDecoder().decode(IntelligencePolicy.self, from: Data(legacy.utf8))
    #expect(policy == IntelligencePolicy(primary: .key, limitCents: 700, alertPercent: 75))
    policy.complexModel = "openai/gpt-6.1-terra"
    policy.recoveryModel = "anthropic/claude-sonnet-5"
    policy.adaptive = true
    policy.reasoning = true
    policy.allowRecovery = false
    let saved = try JSONEncoder().encode(policy)
    #expect(try JSONDecoder().decode(IntelligencePolicy.self, from: saved) == policy)
    policy.select(.gemini)
    #expect(policy == IntelligencePolicy(primary: .gemini, limitCents: 700, alertPercent: 75))
}
