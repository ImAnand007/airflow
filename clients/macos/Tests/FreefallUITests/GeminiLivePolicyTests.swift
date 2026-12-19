import Foundation
import FreefallProtocol
@testable import FreefallUI
import Testing

@Suite struct GeminiLivePolicyTests {
    private var defaultFields: [String: Any] {
        [
            "primary": "none", "fallback": "none", "profile": "balanced", "model": "",
            "limit_cents": 0, "alert_percent": 80,
        ]
    }

    private func decode(_ fields: [String: Any]) throws -> IntelligencePolicy {
        let data = try JSONSerialization.data(withJSONObject: fields)

        return try JSONDecoder().decode(IntelligencePolicy.self, from: data)
    }

    private func decode(changes: [String: Any]) throws -> IntelligencePolicy {
        try decode(defaultFields.merging(changes) { _, new in new })
    }

    @Test func missingGeminiLiveFieldDefaultsToOff() throws {
        let policy = try decode(defaultFields)

        #expect(!policy.geminiLive)
        #expect(policy == IntelligencePolicy())
    }

    @Test func geminiLiveOnlyEncodesWhenEnabled() throws {
        let off = try JSONEncoder().encode(IntelligencePolicy())
        let offFields = try #require(JSONSerialization.jsonObject(with: off) as? [String: Any])
        #expect(offFields["gemini_live"] == nil)

        let policy = IntelligencePolicy(primary: .gemini, geminiLive: true)
        let on = try JSONEncoder().encode(policy)
        let onFields = try #require(JSONSerialization.jsonObject(with: on) as? [String: Any])
        #expect(onFields["gemini_live"] as? Bool == true)
        #expect(try JSONDecoder().decode(IntelligencePolicy.self, from: on) == policy)
    }

    @Test func geminiLiveRequiresGeminiAutomaticModelNoBackupAndNoBudget() throws {
        let policy = try decode(changes: ["primary": "gemini", "gemini_live": true])

        #expect(policy.geminiLive)
        #expect(policy.model.isEmpty)
        #expect(policy.fallback == .none)
        #expect(policy.limitCents == 0)
    }

    @Test func geminiLiveRejectsIncompatibleSavedPolicies() {
        let invalidChanges: [[String: Any]] = [
            ["primary": "key", "gemini_live": true],
            ["primary": "vercel", "gemini_live": true],
            ["primary": "claude", "gemini_live": true],
            ["primary": "none", "gemini_live": true],
            ["primary": "gemini", "gemini_live": true, "model": "gemini-3.5-flash"],
            ["primary": "gemini", "gemini_live": true, "fallback": "key"],
            ["primary": "gemini", "gemini_live": true, "limit_cents": 100],
        ]
        for changes in invalidChanges {
            #expect(throws: PolicyValidationError.invalidGeminiLive) {
                _ = try decode(changes: changes)
            }
        }
    }

    @Test func geminiLiveRequiresABooleanJSONValue() {
        let invalidValues: [Any] = [1, "true", NSNull()]
        for value in invalidValues {
            #expect(throws: DecodingError.self) {
                _ = try decode(changes: ["primary": "gemini", "gemini_live": value])
            }
        }
    }

    @Test func geminiLiveStillRejectsOpenRouterRoutingOptions() {
        #expect(throws: PolicyValidationError.routingRequiresOpenRouter) {
            _ = try decode(changes: ["primary": "gemini", "gemini_live": true, "latency_routing": true])
        }
    }

    @Test func switchingAccountsClearsGeminiLive() {
        var policy = IntelligencePolicy(primary: .gemini, geminiLive: true)
        policy.select(.key)
        #expect(!policy.geminiLive)
        #expect(policy.primary == .key)

        policy.select(.gemini)
        #expect(!policy.geminiLive)
    }

    @Test func savedGeminiLivePolicyRoundTrips() throws {
        let directory = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)

        defer { try? FileManager.default.removeItem(at: directory) }
        let url = directory.appending(path: "intelligence.json")
        let policy = IntelligencePolicy(primary: .gemini, geminiLive: true)

        try policy.save(to: url)

        #expect(try IntelligencePolicy.read(from: url) == policy)
    }

    @Test func geminiLiveCopyExplainsExperimentalTextOnlyLimits() {
        let english = Strings(language: "en")
        let spanish = Strings(language: "es-AR")
        let enNote = english.intelligence(.geminiLiveNote).localizedLowercase
        let esNote = spanish.intelligence(.geminiLiveNote).localizedLowercase

        #expect(enNote.contains("experimental"))
        #expect(enNote.contains("text only"))
        #expect(enNote.contains("audio"))
        #expect(enNote.contains("video"))
        #expect(enNote.contains("automatic fallback"))
        #expect(enNote.contains("monthly budget"))
        #expect(enNote.contains("charges"))
        #expect(esNote.contains("experimental"))
        #expect(esNote.contains("solo texto"))
        #expect(esNote.contains("audio"))
        #expect(esNote.contains("video"))
        #expect(esNote.contains("respaldo automático"))
        #expect(esNote.contains("presupuesto mensual"))
        #expect(esNote.contains("cargos"))

        let enRequirements = english.intelligence(.geminiLiveRequirements).localizedLowercase
        let esRequirements = spanish.intelligence(.geminiLiveRequirements).localizedLowercase
        #expect(enRequirements.contains("automatic"))
        #expect(enRequirements.contains("backup"))
        #expect(enRequirements.contains("0"))
        #expect(esRequirements.contains("automático"))
        #expect(esRequirements.contains("respaldo"))
        #expect(esRequirements.contains("0"))
    }
}
