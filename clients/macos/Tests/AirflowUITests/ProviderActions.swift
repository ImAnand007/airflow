import Foundation
import AirflowProtocol
@testable import AirflowUI
import Testing

private func makeVendor(
    _ name: String,
    usable: Bool = true,
    local: Bool = false,
    keyEnv: String? = "TEST_API_KEY"
) throws -> Vendor {
    let key = keyEnv.map { "\"\($0)\"" } ?? "null"
    let json = """
        {"name":"\(name)","key_env":\(key),"local":\(local),"usable":\(usable)}
        """

    return try JSONDecoder().decode(Vendor.self, from: Data(json.utf8))
}

private final class FakeProviderModelPreferences: ProviderModelPreferences {
    private(set) var values: [String: String] = [:]

    func string(forKey key: String) -> String? {
        values[key]
    }

    func setString(_ value: String?, forKey key: String) {
        values[key] = value
    }
}

@Suite struct ProviderActionTests {
    @Test func aConnectedInactiveSubscriptionActivatesInOneClick() {
        let action = ProviderDecision.subscriptionRoute(.claude, connection: .connected, selectedPlanner: .none)
        #expect(action == .activate(.claude))

        let quota = ProviderDecision.subscriptionRoute(.chatgpt, connection: .quota, selectedPlanner: .none)
        #expect(quota == .activate(.chatgpt))
    }

    @Test func aMissingOrSignedOutSubscriptionOpensSetup() {
        let states: [ConnectionState?] = [.missing, .signedOut, .unverified, .failed, nil]
        for state in states {
            let action = ProviderDecision.subscriptionRoute(.claude, connection: state, selectedPlanner: .none)
            #expect(action == .connection(.claude))
        }
    }

    @Test func anActiveSubscriptionClickOpensManagement() {
        let action = ProviderDecision.subscriptionRoute(.claude, connection: .connected, selectedPlanner: .claude)
        #expect(action == .connection(.claude))
        #expect(ProviderDecision.subscriptionState(.claude, connection: .connected, selectedPlanner: .claude) == .inUse)
    }

    @Test func aUsableStoredKeyActivatesItsAccountInOneClick() throws {
        let expected: [(String, Account)] = [
            ("key", .key),
            ("openrouter", .key),
            ("gemini", .gemini),
            ("vercel", .vercel),
            ("anthropic", Account("anthropic")),
            ("compatible", Account("compatible")),
        ]

        for (name, account) in expected {
            let vendor = try makeVendor(name)
            let action = ProviderDecision.vendorRoute(
                vendor, isUsable: true, selectedPlanner: .none, rememberedModel: nil)

            #expect(action == .activate(account))
            #expect(ProviderDecision.vendorState(vendor, isUsable: true, selectedPlanner: .none) == .keyStored)
        }
    }

    @Test func aUsableKeyWithoutADefaultModelPresentsTheModelSheet() throws {
        let vendor = try makeVendor("openai")

        let action = ProviderDecision.vendorRoute(
            vendor, isUsable: true, selectedPlanner: .none, rememberedModel: nil)

        #expect(action == .models(vendor))
    }

    @Test func aUsableKeyWithARememberedValidModelActivatesTheFullAccount() throws {
        let vendor = try makeVendor("openai")

        let action = ProviderDecision.vendorRoute(
            vendor, isUsable: true, selectedPlanner: .none, rememberedModel: "gpt-6")

        #expect(action == .activate(Account("openai:gpt-6")))
    }

    @Test func anInvalidRememberedModelPresentsTheModelSheetAgain() throws {
        let vendor = try makeVendor("openai")

        for model in [" gpt-6", "gpt-6 ", "", "gpt-6\n", "gpt-6\r"] {
            let action = ProviderDecision.vendorRoute(
                vendor, isUsable: true, selectedPlanner: .none, rememberedModel: model)

            #expect(action == .models(vendor))
        }
    }

    @Test func aRememberedModelMustPassTheSharedSpecRules() throws {
        let vendor = try makeVendor("openai")

        #expect(ProviderDecision.rememberedAccount(vendor, model: "gpt-6") == Account("openai:gpt-6"))
        #expect(ProviderDecision.rememberedAccount(vendor, model: "org/model:free.1")
            == Account("openai:org/model:free.1"))

        for model in ["gpt..6", "-gpt", ".gpt", "gpt 6", "gpt\n6", "", "gpt-6 ",
                      "a" + String(repeating: "b", count: 194)] {
            #expect(ProviderDecision.rememberedAccount(vendor, model: model) == nil)
        }
    }

    @Test func aMissingKeyOpensTheVendorSetupSheet() throws {
        let gateway = try makeVendor("gemini")
        #expect(ProviderDecision.vendorRoute(
            gateway, isUsable: false, selectedPlanner: .none, rememberedModel: nil) == .connection(.gemini))

        let other = try makeVendor("openai")
        #expect(ProviderDecision.vendorRoute(
            other, isUsable: false, selectedPlanner: .none, rememberedModel: "gpt-6") == .connection(Account("openai")))

        let compatible = try makeVendor("compatible")
        #expect(ProviderDecision.vendorRoute(
            compatible, isUsable: false, selectedPlanner: .none, rememberedModel: nil) == .connection(Account("compatible")))
        #expect(ProviderDecision.vendorState(compatible, isUsable: false, selectedPlanner: .none) == .configure)
    }

    @Test func aVerifiedKeyIsPutToUseOrAsksForItsModelRightAway() throws {
        let anthropic = try makeVendor("anthropic")
        #expect(ProviderDecision.useRoute(anthropic, rememberedModel: nil) == .activate(Account("anthropic")))

        let openai = try makeVendor("openai")
        #expect(ProviderDecision.useRoute(openai, rememberedModel: nil) == .models(openai))
        #expect(ProviderDecision.useRoute(openai, rememberedModel: "gpt-6") == .activate(Account("openai:gpt-6")))
    }

    @Test func theVendorThatNeedsAnAddressIsOfferedOnlyOnceItCanBeUsed() throws {
        #expect(!ProviderDirectory.isOffered(try makeVendor("compatible", usable: false)))
        #expect(ProviderDirectory.isOffered(try makeVendor("compatible", usable: true)))
        #expect(ProviderDirectory.isOffered(try makeVendor("groq", usable: false)))
        #expect(!ProviderDirectory.isOffered(try makeVendor("ollama", local: true, keyEnv: nil)))
    }

    @Test func clickingAnActiveRemoteVendorOpensManagement() throws {
        let vendor = try makeVendor("openai")
        let selected = Account("openai:gpt-6")

        let action = ProviderDecision.vendorRoute(
            vendor, isUsable: true, selectedPlanner: selected, rememberedModel: "gpt-6")

        #expect(action == .connection(Account("openai")))
        #expect(ProviderDecision.vendorState(vendor, isUsable: true, selectedPlanner: selected) == .inUse)
    }

    @Test func clickingAnyLocalVendorPresentsItsModelSheetWithoutActivating() throws {
        let usable = try makeVendor("ollama", usable: true, local: true, keyEnv: nil)
        let unusable = try makeVendor("lmstudio", usable: false, local: true, keyEnv: nil)

        for vendor in [usable, unusable] {
            #expect(ProviderDecision.vendorRoute(
                vendor, isUsable: vendor.usable, selectedPlanner: .none, rememberedModel: nil) == .models(vendor))
        }
        #expect(ProviderDecision.vendorRoute(
            usable, isUsable: true, selectedPlanner: Account("ollama:llama"), rememberedModel: "llama")
            == .models(usable))
    }

    @Test func localUsabilityShowsNeutralChooseModelNotDetected() throws {
        let vendor = try makeVendor("ollama", usable: true, local: true, keyEnv: nil)
        let state = ProviderDecision.vendorState(vendor, isUsable: true, selectedPlanner: .none)

        #expect(state == .chooseModel)
        if case .neutral = state.tone {} else { Issue.record("Expected the neutral choose model badge") }
        #expect(state.text(Strings(language: "en")) == "Choose model")
        #expect(state.text(Strings(language: "es-AR")) == "Elegir modelo")
    }

    @Test func activeStateReadsSelectedPlannerAcrossModelSpecsAndAliases() throws {
        #expect(ProviderDecision.isActive(.key, selectedPlanner: Account("key:deepseek/model")))
        #expect(ProviderDecision.isActive(.key, selectedPlanner: Account("openrouter:deepseek/model")))
        #expect(!ProviderDecision.isActive(.key, selectedPlanner: .auto))
        #expect(!ProviderDecision.isActive(.key, selectedPlanner: .none))
        #expect(!ProviderDecision.isActive(.gemini, selectedPlanner: Account("key:gemini/model")))

        let vendor = try makeVendor("openai")
        #expect(ProviderDecision.vendorState(
            vendor, isUsable: true, selectedPlanner: Account("openai:gpt-6")) == .inUse)
    }

    @Test func storedModelMemoryKeepsOnlyTheModelIDPerRemoteVendor() throws {
        let preferences = FakeProviderModelPreferences()
        let memory = ProviderModelMemory(preferences: preferences)
        let openai = try makeVendor("openai")
        let ollama = try makeVendor("ollama", local: true, keyEnv: nil)

        memory.remember(Account("openai:gpt-6"))

        #expect(preferences.values == [ProviderModelMemory.key(forVendor: "openai"): "gpt-6"])
        #expect(memory.modelID(for: openai) == "gpt-6")

        memory.remember(Account("ollama:llama"))
        memory.remember(Account("openai:bad\nmodel"))
        memory.remember(Account("unknown:model"))
        memory.remember(Account("openai"))

        #expect(preferences.values == [ProviderModelMemory.key(forVendor: "openai"): "gpt-6"])
        #expect(memory.modelID(for: ollama) == nil)
    }

    @Test func storedModelMemoryRejectsAnInvalidStoredModelAndKeepsColons() throws {
        let preferences = FakeProviderModelPreferences()
        let memory = ProviderModelMemory(preferences: preferences)
        let vendor = try makeVendor("openai")

        preferences.setString(" gpt-6 ", forKey: ProviderModelMemory.key(forVendor: "openai"))
        #expect(memory.modelID(for: vendor) == nil)

        preferences.setString("deepseek/deepseek-v4.1-flash-1214:nitro",
                              forKey: ProviderModelMemory.key(forVendor: "openai"))
        #expect(memory.modelID(for: vendor) == "deepseek/deepseek-v4.1-flash-1214:nitro")
    }

    @Test func storedModelMemoryUsesTheSharedSpecRulesForCharactersAndLength() throws {
        let preferences = FakeProviderModelPreferences()
        let memory = ProviderModelMemory(preferences: preferences)
        let vendor = try makeVendor("openai")
        let key = ProviderModelMemory.key(forVendor: "openai")

        for model in ["gpt..6", "-gpt", ".gpt", "gpt 6", "a" + String(repeating: "b", count: 194)] {
            memory.remember(Account("openai:\(model)"))
        }
        #expect(preferences.values.isEmpty)

        for stored in ["gpt..6", "-gpt", String(repeating: "b", count: 194)] {
            preferences.setString(stored, forKey: key)
            #expect(memory.modelID(for: vendor) == nil)
        }
    }

    @Test func rememberedOpenRouterModelUsesTheSameAccountAlias() throws {
        let preferences = FakeProviderModelPreferences()
        let memory = ProviderModelMemory(preferences: preferences)
        let vendor = try makeVendor("key")

        memory.remember(Account("openrouter:some/model"))

        #expect(preferences.values == [ProviderModelMemory.key(forVendor: "key"): "some/model"])
        #expect(memory.modelID(for: vendor) == "some/model")
    }

    @Test func contextMenusExposeModelKeyAndDisconnectManagement() throws {
        let openai = try makeVendor("openai")
        let local = try makeVendor("ollama", local: true, keyEnv: nil)

        #expect(ProviderDecision.vendorMenu(openai, isUsable: true)
            == [.chooseModel, .replaceKey, .disconnect])
        #expect(ProviderDecision.vendorMenu(openai, isUsable: false) == [.replaceKey])
        #expect(ProviderDecision.vendorMenu(local, isUsable: true) == [.chooseModel])
        #expect(ProviderDecision.subscriptionMenu(connection: .connected) == [.disconnect])
        #expect(ProviderDecision.subscriptionMenu(connection: .signedOut).isEmpty)
    }

    @Test func disconnectFailureCopyIsLocalizedAndAccurate() {
        let english = Strings(language: "en")
        let spanish = Strings(language: "es-AR")
        let keychain = ProviderDisconnectFailure(ConnectionError.keychainFailure)
        let generic = ProviderDisconnectFailure(ConnectionError.commandFailed)

        #expect(keychain == .keychain)
        #expect(generic == .failed)
        #expect(keychain.text(english).localizedCaseInsensitiveContains("keychain"))
        #expect(keychain.text(english).localizedCaseInsensitiveContains("remove"))
        #expect(!keychain.text(english).localizedCaseInsensitiveContains("save"))
        #expect(!keychain.text(english).localizedCaseInsensitiveContains("verify"))
        #expect(keychain.text(spanish).localizedCaseInsensitiveContains("llavero"))
        #expect(keychain.text(spanish).localizedCaseInsensitiveContains("quitar"))
        #expect(!keychain.text(spanish).localizedCaseInsensitiveContains("guardar"))
        #expect(generic.text(english).localizedCaseInsensitiveContains("disconnect"))
        #expect(!generic.text(english).localizedCaseInsensitiveContains("verify"))
        #expect(generic.text(spanish).localizedCaseInsensitiveContains("desconectar"))
        #expect(keychain.text(english) != keychain.text(spanish))
        #expect(generic.text(english) != generic.text(spanish))
    }

    @Test func builtInGatewayAccountsDoNotOfferChooseModelInTheMenu() throws {
        for name in ["key", "gemini", "vercel", "anthropic", "compatible"] {
            let vendor = try makeVendor(name)

            #expect(ProviderDecision.vendorMenu(vendor, isUsable: true) == [.replaceKey, .disconnect])
            #expect(ProviderDecision.vendorMenu(vendor, isUsable: false) == [.replaceKey])
        }
    }

    @Test func providerActionCancelRefreshesUsabilityOnlyAfterSavedStateChange() {
        #expect(!ProviderDecision.didSavedStateChange(from: nil, to: .quota))
        #expect(!ProviderDecision.didSavedStateChange(from: .missing, to: .missing))
        #expect(!ProviderDecision.didSavedStateChange(from: .connected, to: .connected))
        #expect(ProviderDecision.didSavedStateChange(from: .missing, to: .quota))
        #expect(ProviderDecision.didSavedStateChange(from: .connected, to: .unverified))
    }
}
