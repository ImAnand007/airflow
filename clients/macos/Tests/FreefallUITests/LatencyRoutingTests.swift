import Foundation
import FreefallProtocol
@testable import FreefallUI
import Testing

@Test func latencyRoutingDefaultsToOffWhenDecodingLegacyPolicy() throws {
    let legacy = """
        {"primary":"key","fallback":"none","profile":"balanced","model":"","limit_cents":0,"alert_percent":80}
        """

    let policy = try JSONDecoder().decode(IntelligencePolicy.self, from: Data(legacy.utf8))

    #expect(policy.latencyRouting == false)
}

@Test func latencyRoutingRoundTripsThroughSavedPolicy() throws {
    var policy = IntelligencePolicy(primary: .key)
    policy.latencyRouting = true

    let encoded = try JSONEncoder().encode(policy)
    let fields = try #require(JSONSerialization.jsonObject(with: encoded) as? [String: Any])
    let decoded = try JSONDecoder().decode(IntelligencePolicy.self, from: encoded)

    #expect(fields["latency_routing"] as? Bool == true)
    #expect(decoded == policy)
    #expect(decoded.latencyRouting == true)
}

@Test func latencyRoutingEncodesFalseByDefault() throws {
    let encoded = try JSONEncoder().encode(IntelligencePolicy(primary: .key))
    let fields = try #require(JSONSerialization.jsonObject(with: encoded) as? [String: Any])

    #expect(fields["latency_routing"] as? Bool == false)
}

@Test func switchingAccountsResetsLatencyRouting() {
    var policy = IntelligencePolicy(primary: .key)
    policy.latencyRouting = true

    policy.select(.gemini)

    #expect(policy.latencyRouting == false)
}
