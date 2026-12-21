import Foundation
import FreefallProtocol
@testable import FreefallUI
import Testing

@Suite struct PlannerAccountsTests {
    private func withTemporaryDirectory(_ check: (URL) throws -> Void) throws {
        let directory = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)

        defer { try? FileManager.default.removeItem(at: directory) }
        try check(directory)
    }

    private func vendor(_ name: String, local: Bool = false) throws -> Vendor {
        let json = #"{"name":"\#(name)","key_env":null,"local":\#(local),"usable":true}"#
        return try JSONDecoder().decode(Vendor.self, from: Data(json.utf8))
    }

    @Test func vendorModelAccountPresentsVendorNameAndSelectedModel() throws {
        let english = Strings(language: "en")
        let model = Account("groq:llama-3.3-70b-versatile")
        let vendor = try #require(AccountVendor(model))

        #expect(vendor.title(vendors: [], strings: english) == "Groq")
        #expect(vendor.modelLabel(strings: english) == "llama-3.3-70b-versatile")

        let catalog = Account("key:deepseek/deepseek-v4.1-flash-1214:nitro")
        let catalogVendor = try #require(AccountVendor(catalog))
        #expect(catalogVendor.title(vendors: [], strings: english) == "OpenRouter")
        #expect(catalogVendor.modelLabel(strings: english) == "DeepSeek V4.1 Flash 1214 Nitro")
    }

    @Test func plainVendorAccountUsesVendorNameAndProviderDefault() throws {
        let english = Strings(language: "en")
        let spanish = Strings(language: "es-AR")
        let openAI = try #require(AccountVendor(Account("openai")))

        #expect(openAI.title(vendors: [], strings: english) == "OpenAI")
        #expect(openAI.modelLabel(strings: english) == "Provider default")
        #expect(openAI.modelLabel(strings: spanish) == "Predeterminado del proveedor")

        let local = try #require(AccountVendor(Account("local")))
        #expect(local.title(vendors: [try vendor("local", local: true)], strings: english) == "llama.cpp")
    }

    @Test func unknownAccountKeepsItsVendorAndModelWithoutPolicyControls() throws {
        let english = Strings(language: "en")
        let account = Account("mystery:model-x")
        let vendor = try #require(AccountVendor(account))

        #expect(!PlannerAccount.isPolicyAccount(account))
        #expect(vendor.title(vendors: [], strings: english) == "mystery")
        #expect(vendor.modelLabel(strings: english) == "model-x")
    }

    @Test func policyAccountsAreTheSavedPolicySet() {
        for account in Account.gateways + Account.subscriptions + [.none] {
            #expect(PlannerAccount.isPolicyAccount(account))
            #expect(AccountVendor(account) == nil)
        }

        for account in [Account.auto, Account("openai"), Account("groq:model"), Account("local")] {
            #expect(!PlannerAccount.isPolicyAccount(account))
        }
        #expect(AccountVendor(Account.auto) == nil)
    }

    @Test func unsupportedAccountDoesNotRewriteSavedPolicy() {
        let policy = IntelligencePolicy(primary: .key, fallback: .vercel, profile: "precise",
                                        model: "deepseek/deepseek-v4.1-flash-1214:nitro", limitCents: 500,
                                        alertPercent: 75)
        for account in [Account("groq:llama-3.3-70b-versatile"), Account("openai"), Account("local"), Account.auto] {
            #expect(PlannerPolicy.aligned(policy, to: account) == policy)
        }
    }

    @Test func supportedAccountStillAlignsPolicyAndKeepsBudget() {
        let policy = IntelligencePolicy(primary: .key, fallback: .vercel, profile: "precise",
                                        model: "deepseek/deepseek-v4.1-flash-1214:nitro", limitCents: 500,
                                        alertPercent: 75)

        #expect(PlannerPolicy.aligned(policy, to: .gemini)
            == IntelligencePolicy(primary: .gemini, limitCents: 500, alertPercent: 75))
        #expect(PlannerPolicy.aligned(policy, to: .key) == policy)
    }

    @Test func budgetSaveOnUnsupportedAccountPreservesPolicyAndActiveChoice() throws {
        try withTemporaryDirectory { directory in
            let url = directory.appending(path: "intelligence.json")
            let existing = IntelligencePolicy(primary: .key, fallback: .vercel, profile: "precise",
                                              model: "deepseek/deepseek-v4.1-flash-1214:nitro",
                                              limitCents: 500, alertPercent: 75)
            try existing.save(to: url)
            let active = Account("groq:llama-3.3-70b-versatile")
            var updated = PlannerPolicy.aligned(existing, to: active)
            updated.limitCents = 1_200
            updated.alertPercent = 90

            #expect(PlannerPolicy.save(updated, to: url, isLoaded: true) == .saved)
            #expect(try IntelligencePolicy.read(from: url) == updated)
            #expect(PlannerPolicy.guideChanges(for: active) == nil)
        }
    }

    @Test func readFailurePreventsOverwritingTheSavedPolicy() throws {
        try withTemporaryDirectory { directory in
            let url = directory.appending(path: "intelligence.json")
            let existing = IntelligencePolicy(primary: .key, limitCents: 500)
            try existing.save(to: url)
            let updated = IntelligencePolicy(primary: .key, limitCents: 1_200)

            #expect(PlannerPolicy.save(updated, to: url, isLoaded: false) == .readFailed)
            #expect(try IntelligencePolicy.read(from: url) == existing)
            #expect(PlannerPolicy.load(from: url) == existing)

            try Data("not json".utf8).write(to: url)
            #expect(PlannerPolicy.load(from: url) == nil)
        }
    }

    @Test func policySavesOnlySendGuideChangesForSupportedAccounts() {
        let key = PlannerPolicy.guideChanges(for: .key)
        #expect(key?.account == .key)
        #expect(key?.cloud == .auto)

        let none = PlannerPolicy.guideChanges(for: .none)
        #expect(none?.account == Account.none)
        #expect(none?.cloud == .off)

        for account in [Account.auto, Account("openai"), Account("groq:model")] {
            #expect(PlannerPolicy.guideChanges(for: account) == nil)
        }
    }

    @Test func providersHintHasNoHardcodedProviderCount() {
        let hint = SettingsPage.providers.hint

        #expect(!hint.en.localizedCaseInsensitiveContains("nineteen"))
        #expect(!hint.es.localizedCaseInsensitiveContains("diecinueve"))
        #expect(hint.en.localizedCaseInsensitiveContains("model"))
        #expect(hint.es.localizedCaseInsensitiveContains("modelo"))
    }
}
