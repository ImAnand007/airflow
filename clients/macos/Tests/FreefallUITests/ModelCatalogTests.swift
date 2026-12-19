import Foundation
import FreefallProtocol
@testable import FreefallUI
import Testing

@Suite struct ModelCatalogTests {
    private func decode(_ changes: [String: Any]) throws -> IntelligencePolicy {
        let fields: [String: Any] = [
            "primary": "none", "fallback": "none", "profile": "balanced", "model": "",
            "limit_cents": 0, "alert_percent": 80,
        ].merging(changes) { _, new in new }
        let data = try JSONSerialization.data(withJSONObject: fields)

        return try JSONDecoder().decode(IntelligencePolicy.self, from: data)
    }

    @Test func plannerModelMetadataRoundTrips() throws {
        let source = """
            {"id":"openai/gpt-6.1-terra","name":"GPT-6.1 Terra","recommendation":"balanced","vision":true}
            """
        let model = try JSONDecoder().decode(PlannerModel.self, from: Data(source.utf8))

        #expect(model.id == "openai/gpt-6.1-terra")
        #expect(model.name == "GPT-6.1 Terra")
        #expect(model.recommendation == "balanced")
        #expect(model.vision)
        let encoded = try JSONEncoder().encode(model)
        #expect(try JSONDecoder().decode(PlannerModel.self, from: encoded) == model)
    }

    @Test func everyProviderExposesModelsAndDerivedIdentifiers() {
        for account in [Account.key, .vercel, .gemini, .chatgpt, .claude] {
            #expect(!account.menuModels.isEmpty)
            #expect(account.models == account.menuModels.map(\.id))
        }
        #expect(Account.auto.menuModels.isEmpty)
        #expect(Account.none.models.isEmpty)
    }

    @Test func eachProviderOffersExactlyOneModelPerRecommendation() {
        for account in [Account.key, .vercel, .gemini, .chatgpt, .claude] {
            for recommendation in ["fast", "balanced", "precise"] {
                #expect(account.menuModels.filter { $0.recommendation == recommendation }.count == 1)
            }
        }
    }

    @Test func gatewayModelsUsePrefixedIDsAndGeminiStaysDirect() {
        let gemini = Account.gemini.models
        let vercel = Account.vercel.models
        let key = Account.key.models

        #expect(gemini.first == "gemini-3.1-flash-lite")
        #expect(gemini.last == "gemini-3.5-flash")
        #expect(gemini.allSatisfy { !$0.contains("/") })
        #expect(vercel.first == "google/gemini-3.1-flash-lite")
        #expect(vercel.last == "google/gemini-3.5-flash")
        #expect(vercel.allSatisfy { $0.contains("/") })
        #expect(key.allSatisfy { $0.contains("/") })
        #expect(Account.key.menuModels.last?.vision == false)
    }

    @Test func textOnlyOpenRouterModelsCannotBeVisualRoutes() throws {
        let menu = Account.key.menuModels
        let textOnly = menu.filter { !$0.vision }.map(\.id)
        let vision = menu.filter(\.vision).map(\.id)

        #expect(textOnly.contains("deepseek/deepseek-v4-pro"))
        for model in textOnly {
            #expect(throws: PolicyValidationError.invalidVisualModel) {
                _ = try decode(["primary": "key", "visual_model": model])
            }
        }
        for model in vision {
            try #expect(decode(["primary": "key", "visual_model": model]).visualModel == model)
        }
    }

    @Test func subscriptionCLIAccountsOfferTheirOwnModels() throws {
        let claude = Account.claude.models
        let chatgpt = Account.chatgpt.models

        for alias in ["sonnet", "haiku", "opus"] {
            #expect(claude.contains(alias))
        }
        #expect(claude.contains { !["sonnet", "haiku", "opus"].contains($0) })
        for model in ["gpt-6.1-terra", "gpt-6.2-sol", "gpt-6.3-astra", "gpt-6-luna"] {
            #expect(chatgpt.contains(model))
        }
        try #expect(decode(["primary": "claude", "model": "sonnet"]).model == "sonnet")
        try #expect(decode(["primary": "chatgpt", "model": "gpt-6.1-terra"]).model == "gpt-6.1-terra")
    }

    @Test func cliModelsAreRejectedByOtherAccounts() {
        let rejected = [("chatgpt", "sonnet"), ("claude", "gpt-6.1-terra"), ("key", "sonnet"),
                        ("gemini", "gpt-6.1-terra"), ("vercel", "sonnet")]
        for (primary, model) in rejected {
            #expect(throws: PolicyValidationError.invalidModel) {
                _ = try decode(["primary": primary, "model": model])
            }
        }
    }

    @Test func missingOrMalformedCatalogFailsClosed() throws {
        let directory = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)

        defer { try? FileManager.default.removeItem(at: directory) }
        #expect(ModelCatalog.read(from: directory.appending(path: "missing.json")) == nil)
        let malformed = directory.appending(path: "model_menu.json")
        try Data(#"{"key":[]}"#.utf8).write(to: malformed)
        #expect(ModelCatalog.read(from: malformed) == nil)
    }
}
