import Foundation
import FreefallProtocol
@testable import FreefallUI
import Testing

@Suite struct PolicyParityTests {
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

    private func withTemporaryDirectory(_ check: (URL) throws -> Void) throws {
        let directory = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)

        defer { try? FileManager.default.removeItem(at: directory) }
        try check(directory)
    }

    @Test func missingPolicyFileReturnsValidDefaults() throws {
        try withTemporaryDirectory { directory in
            let url = directory.appending(path: "intelligence.json")

            try #expect(IntelligencePolicy.read(from: url) == IntelligencePolicy())
            #expect(!FileManager.default.fileExists(atPath: url.path))
        }
    }

    @Test func legacyPolicyWithoutRoutingFieldsUsesCompatibleDefaults() throws {
        let policy = try decode(defaultFields)

        #expect(policy == IntelligencePolicy())
        #expect(policy.allowRecovery)
    }

    @Test func savedPolicyAllowsOnlyExplicitProviders() throws {
        for account in [Account.key, .gemini, .vercel, .claude, .chatgpt, .none] {
            let policy = try decode(changes: ["primary": account.rawValue, "fallback": account.rawValue])

            #expect(policy.primary == account)
            #expect(policy.fallback == account)
        }

        #expect(throws: PolicyValidationError.invalidProvider) {
            _ = try decode(changes: ["primary": Account.auto.rawValue])
        }
        #expect(throws: PolicyValidationError.invalidProvider) {
            _ = try decode(changes: ["fallback": Account.auto.rawValue])
        }
        #expect(throws: PolicyValidationError.invalidProvider) {
            _ = try decode(changes: ["primary": "unknown", "fallback": "unknown"])
        }
    }

    @Test func modelMustBelongToPrimaryProvider() throws {
        try #expect(decode(changes: ["primary": "key", "model": "deepseek/deepseek-v4-pro"]).model
            == "deepseek/deepseek-v4-pro")
        try #expect(decode(changes: ["primary": "gemini", "model": "gemini-3.5-flash"]).model
            == "gemini-3.5-flash")
        try #expect(decode(changes: ["primary": "vercel", "model": "google/gemini-3.1-flash-lite"]).model
            == "google/gemini-3.1-flash-lite")

        let rejected = [("key", "gemini-3.5-flash"), ("gemini", "google/gemini-3.5-flash"),
                        ("vercel", "gemini-3.5-flash"), ("claude", "gemini-3.5-flash")]
        for (primary, model) in rejected {
            #expect(throws: PolicyValidationError.invalidModel) {
                _ = try decode(changes: ["primary": primary, "model": model])
            }
        }
    }

    @Test func newGeminiModelsKeepExpectedAccountOrder() {
        let addedDirect = ["gemini-3.5-flash-lite", "gemini-3.8-flash"]

        #expect(Account.gemini.models.first == "gemini-3.1-flash-lite")
        #expect(Account.gemini.models.last == "gemini-3.5-flash")
        #expect(Account.vercel.models.first == "google/gemini-3.1-flash-lite")
        #expect(Account.vercel.models.last == "google/gemini-3.5-flash")
        #expect(Array(Account.key.models.prefix(7)) == [
            "deepseek/deepseek-v4.1-flash-1214:nitro", "deepseek/deepseek-v4.1-flash-1214",
            "google/gemini-3.5-flash", "google/gemini-3.5-flash-lite", "google/gemini-3.8-flash",
            "openai/gpt-6.1-terra", "anthropic/claude-sonnet-5",
        ])
        #expect(Account.key.models.last == "deepseek/deepseek-v4-pro")
        for model in addedDirect {
            #expect(Account.gemini.models.contains(model))
            #expect(Account.vercel.models.contains("google/" + model))
            #expect(Account.key.models.contains("google/" + model))
        }
    }

    @Test func newGeminiModelsRoundTripForEveryAccountAndRoutingRole() throws {
        let directModels = ["gemini-3.5-flash-lite", "gemini-3.8-flash"]
        for model in directModels {
            let policy = try decode(changes: ["primary": "gemini", "model": model])
            let saved = try JSONEncoder().encode(policy)

            #expect(try JSONDecoder().decode(IntelligencePolicy.self, from: saved) == policy)
        }

        let gatewayModels = directModels.map { "google/" + $0 }
        for model in gatewayModels {
            let policy = try decode(changes: ["primary": "vercel", "model": model])
            let saved = try JSONEncoder().encode(policy)

            #expect(try JSONDecoder().decode(IntelligencePolicy.self, from: saved) == policy)
        }

        for model in gatewayModels {
            let policy = try decode(changes: [
                "primary": "key", "model": model, "complex_model": model,
                "visual_model": model, "recovery_model": model,
            ])
            let saved = try JSONEncoder().encode(policy)

            #expect(policy.model == model)
            #expect(policy.complexModel == model)
            #expect(policy.visualModel == model)
            #expect(policy.recoveryModel == model)
            #expect(try JSONDecoder().decode(IntelligencePolicy.self, from: saved) == policy)
        }
    }

    @Test func newGeminiModelsRejectWrongPrefixesAndLiveIdentifiers() throws {
        let directModels = ["gemini-3.5-flash-lite", "gemini-3.8-flash"]
        let prefixedModels = directModels.map { "google/" + $0 }
        let liveModels = ["gemini-3.5-flash-live", "gemini-3.8-flash-live", "gemini-3.5-flash-lite-live",
                          "gemini-live-2.5-flash", "google/gemini-3.5-flash-live", "google/gemini-3.8-flash-live",
                          "google/gemini-3.5-flash-lite-live", "google/gemini-live-2.5-flash"]
        for model in prefixedModels + liveModels {
            #expect(throws: PolicyValidationError.invalidModel) {
                _ = try decode(changes: ["primary": "gemini", "model": model])
            }
        }

        let rejectedGateway = directModels + liveModels
        for primary in ["key", "vercel"] {
            for model in rejectedGateway {
                #expect(throws: PolicyValidationError.invalidModel) {
                    _ = try decode(changes: ["primary": primary, "model": model])
                }
            }
        }

        for model in rejectedGateway {
            #expect(throws: PolicyValidationError.invalidVisualModel) {
                _ = try decode(changes: ["primary": "key", "visual_model": model])
            }
            for field in ["complex_model", "recovery_model"] {
                #expect(throws: PolicyValidationError.invalidRoutingModel) {
                    _ = try decode(changes: ["primary": "key", field: model])
                }
            }
        }
    }

    @Test func profileLimitAndAlertThresholdMatchOfferedChoices() throws {
        for profile in ["balanced", "fast", "precise"] {
            try #expect(decode(changes: ["profile": profile]).profile == profile)
        }
        #expect(throws: PolicyValidationError.invalidProfile) {
            _ = try decode(changes: ["profile": "other"])
        }

        try #expect(decode(changes: ["limit_cents": 100_000_000]).limitCents == 100_000_000)
        for limit in [-1, 100_000_001] {
            #expect(throws: PolicyValidationError.invalidLimit) {
                _ = try decode(changes: ["limit_cents": limit])
            }
        }

        for threshold in [50, 75, 80, 90, 100] {
            try #expect(decode(changes: ["alert_percent": threshold]).alertPercent == threshold)
        }
        for threshold in [49, 85, 110] {
            #expect(throws: PolicyValidationError.invalidAlert) {
                _ = try decode(changes: ["alert_percent": threshold])
            }
        }
    }

    @Test func numericFieldsAndFlagsRequireTheirJSONTypes() {
        let invalidNumbers: [Any] = [true, "10", NSNull()]
        for field in ["limit_cents", "alert_percent"] {
            for value in invalidNumbers {
                #expect(throws: DecodingError.self) {
                    _ = try decode(changes: [field: value])
                }
            }
        }

        let invalidFlags: [Any] = [1, "true", NSNull()]
        for field in ["reasoning", "adaptive", "allow_recovery", "latency_routing"] {
            for value in invalidFlags {
                #expect(throws: DecodingError.self) {
                    _ = try decode(changes: [field: value])
                }
            }
        }
    }

    @Test func routingModelsUseSupportedLists() throws {
        let policy = try decode(changes: [
            "primary": "key", "complex_model": "openai/gpt-6.1-terra",
            "visual_model": "anthropic/claude-sonnet-5", "recovery_model": "deepseek/deepseek-v4-pro",
        ])
        #expect(policy.complexModel == "openai/gpt-6.1-terra")
        #expect(policy.visualModel == "anthropic/claude-sonnet-5")
        #expect(policy.recoveryModel == "deepseek/deepseek-v4-pro")

        #expect(throws: PolicyValidationError.invalidVisualModel) {
            _ = try decode(changes: ["primary": "key", "visual_model": "deepseek/deepseek-v4-pro"])
        }
        for field in ["complex_model", "recovery_model"] {
            #expect(throws: PolicyValidationError.invalidRoutingModel) {
                _ = try decode(changes: ["primary": "key", field: "unlisted"])
            }
        }
    }

    @Test func routingOptionsRequireOpenRouterPrimary() throws {
        let routingChanges: [(String, Any)] = [
            ("complex_model", "openai/gpt-6.1-terra"), ("visual_model", "anthropic/claude-sonnet-5"),
            ("recovery_model", "deepseek/deepseek-v4-pro"), ("reasoning", true), ("adaptive", true),
            ("allow_recovery", false), ("latency_routing", true),
        ]
        for (field, value) in routingChanges {
            for primary in ["none", "gemini", "vercel", "claude", "chatgpt"] {
                #expect(throws: PolicyValidationError.routingRequiresOpenRouter) {
                    _ = try decode(changes: ["primary": primary, field: value])
                }
            }
        }
    }

    @Test func savedPolicyRejectsUnknownAndMissingRequiredFields() throws {
        #expect(throws: PolicyValidationError.unknownField("unrecognized")) {
            _ = try decode(changes: ["unrecognized": 1])
        }

        var missing = defaultFields
        missing.removeValue(forKey: "limit_cents")
        #expect(throws: DecodingError.self) {
            _ = try decode(missing)
        }
    }

    @Test func invalidSavedPolicyIsRejectedWithoutChangingTheFile() throws {
        try withTemporaryDirectory { directory in
            let url = directory.appending(path: "intelligence.json")
            let invalid = """
                {"primary":"key","fallback":"none","profile":"balanced","model":"","limit_cents":0,"alert_percent":110}
                """
            try Data(invalid.utf8).write(to: url)

            #expect(throws: PolicyValidationError.invalidAlert) {
                _ = try IntelligencePolicy.read(from: url)
            }
            try #expect(Data(contentsOf: url) == Data(invalid.utf8))
        }
    }

    @Test func invalidPolicyCannotOverwriteSavedSettings() throws {
        try withTemporaryDirectory { directory in
            let url = directory.appending(path: "intelligence.json")
            let saved = IntelligencePolicy(primary: .key, limitCents: 700, alertPercent: 75)
            try saved.save(to: url)
            let original = try Data(contentsOf: url)
            var invalid = saved
            invalid.primary = .gemini
            invalid.latencyRouting = true

            #expect(throws: PolicyValidationError.routingRequiresOpenRouter) {
                try invalid.save(to: url)
            }
            try #expect(Data(contentsOf: url) == original)
        }
    }
}
