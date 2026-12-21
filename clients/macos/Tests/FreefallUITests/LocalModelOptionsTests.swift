@testable import FreefallProtocol
import FreefallSetup
@testable import FreefallUI
import Foundation
import Testing

private let localVendor = Vendor(name: "ollama", keyEnv: nil, local: true, usable: true)
private let remoteVendor = Vendor(name: "groq", keyEnv: "GROQ_API_KEY", local: false, usable: true)

@Test func localModelSheetValidatesTagsAndCaseAgainstTheSpecAndCatalog() {
    #expect(LocalModelSpec.account(vendor: "ollama", model: "qwen3") == Account("ollama:qwen3"))
    #expect(LocalModelSpec.account(vendor: "ollama", model: "Qwen3-14B") == Account("ollama:Qwen3-14B"))
    #expect(LocalModelSpec.account(vendor: "key", model: "deepseek/deepseek-v4.1-flash-1214:nitro")
        == Account("key:deepseek/deepseek-v4.1-flash-1214:nitro"))
    #expect(LocalModelSpec.account(vendor: "vllm", model: "meta-llama/Llama-4-70B")
        == Account("vllm:meta-llama/Llama-4-70B"))
    #expect(LocalModelSpec.account(vendor: "ollama", model: "bad model") == nil)
    #expect(LocalModelSpec.account(vendor: "ollama", model: "qwen..3") == nil)
    #expect(LocalModelSpec.account(vendor: "Groq", model: "llama") == nil)
    #expect(LocalModelSpec.account(vendor: "nobody", model: "model") == nil)
    #expect(LocalModelSpec.account(vendor: "ollama", model: "a" + String(repeating: "b", count: 192)) != nil)
    #expect(LocalModelSpec.account(vendor: "ollama", model: "a" + String(repeating: "b", count: 194)) == nil)
}

@Test func localModelSheetChoicesKeepOrderDeduplicateAndIncludeTheActiveModel() {
    let choices = LocalModelSpec.choices(
        listed: ["llama-3", "bad model", "qwen3", "llama-3"],
        activeModel: "qwen3", vendor: localVendor)

    #expect(choices.map(\.id) == ["llama-3", "qwen3"])
    #expect(choices.map(\.isActive) == [false, true])
}

@Test func localModelSheetChoicesExcludeAnActiveModelTheServerDidNotList() {
    let choices = LocalModelSpec.choices(listed: ["llama-3"], activeModel: "qwen3", vendor: localVendor)

    #expect(choices.map(\.id) == ["llama-3"])
    #expect(choices.allSatisfy { !$0.isActive })
}

@Test func localModelSheetEmptyListingHidesTheActiveModelFromTheChoices() {
    #expect(LocalModelSpec.choices(listed: [], activeModel: "qwen3", vendor: localVendor).isEmpty)
    #expect(LocalModelSpec.state(isListing: false, listed: [], activeModel: "qwen3", vendor: remoteVendor)
        == .empty(isLocal: false))
}

@Test func localModelSheetStateShowsLoadingAndActionableEmptyForLocalAndRemote() {
    #expect(LocalModelSpec.state(isListing: true, listed: ["qwen3"], activeModel: nil, vendor: localVendor)
        == .loading)
    #expect(LocalModelSpec.state(isListing: false, listed: [], activeModel: "qwen3", vendor: localVendor)
        == .empty(isLocal: true))
    #expect(LocalModelSpec.state(isListing: false, listed: ["bad model"], activeModel: nil, vendor: remoteVendor)
        == .empty(isLocal: false))
    #expect(LocalModelSpec.state(isListing: false, listed: ["llama-3"], activeModel: "llama-3", vendor: remoteVendor)
        == .models([LocalModelChoice(id: "llama-3", isActive: true)]))
}

@Test func localModelSheetActiveModelMatchesVendorAliases() {
    let openRouter = Vendor(name: "openrouter", keyEnv: "OPENROUTER_API_KEY", local: false, usable: true)

    #expect(LocalModelSpec.activeModel(for: Account("key:some-model"), vendor: openRouter) == "some-model")
    #expect(LocalModelSpec.activeModel(for: Account("openrouter:some-model"), vendor: openRouter) == "some-model")
    #expect(LocalModelSpec.activeModel(for: Account("key"), vendor: openRouter) == nil)
    #expect(LocalModelSpec.activeModel(for: Account("groq:llama"), vendor: openRouter) == nil)
}

@Test @MainActor func localModelSheetAcceptsTheExactMemberwiseInitializer() {
    let setup = Setup(source: .development, root: URL(filePath: "/unused"))
    let guide = Guide(setup: setup, strings: Strings(language: "en"))
    let sheet = LocalModelSheet(guide: guide, vendor: localVendor, select: { _ in }, dismiss: {})

    #expect(type(of: sheet) == LocalModelSheet.self)
}

@Test func localModelSheetCopyIsLocalizedForBothLanguages() {
    let english = Strings(language: "en")
    let spanish = Strings(language: "es-AR")

    #expect(english(LocalModelCopy.loading) != spanish(LocalModelCopy.loading))
    #expect(english(LocalModelCopy.localEmpty) != spanish(LocalModelCopy.localEmpty))
    #expect(english(LocalModelCopy.remoteEmpty) != spanish(LocalModelCopy.remoteEmpty))
    #expect(english(LocalModelCopy.empty(isLocal: true)).contains("server"))
    #expect(spanish(LocalModelCopy.empty(isLocal: true)).contains("servidor"))
    #expect(english(LocalModelCopy.empty(isLocal: true)).contains("retry"))
    #expect(spanish(LocalModelCopy.empty(isLocal: true)).contains("reintent"))
    #expect(english(LocalModelCopy.empty(isLocal: false)).contains("key"))
    #expect(spanish(LocalModelCopy.empty(isLocal: false)).contains("clave"))
}
