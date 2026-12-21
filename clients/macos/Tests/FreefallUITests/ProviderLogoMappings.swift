import Foundation
import FreefallProtocol
import Testing
@testable import FreefallUI

@Suite struct ProviderLogoMappings {
    @Test func everyProviderAccountMapsToItsBundledLogoStem() {
        let mappings: [String: String?] = [
            "key": "openrouter",
            "openrouter": "openrouter",
            "chatgpt": "openai",
            "openai": "openai",
            "claude": "claude-color",
            "anthropic": "claude-color",
            "gemini": "gemini-color",
            "vercel": "vercel",
            "deepseek": "deepseek-color",
            "groq": "groq",
            "xai": "xai",
            "mistral": "mistral-color",
            "together": "together-color",
            "fireworks": "fireworks-color",
            "cerebras": "cerebras-color",
            "nvidia": "nvidia-color",
            "huggingface": "huggingface-color",
            "local": "llamacpp-color",
            "ollama": "ollama",
            "lmstudio": "lmstudio",
            "vllm": "vllm-color",
            "compatible": nil,
        ]

        for (name, stem) in mappings {
            #expect(Account(name).logoName == stem)
        }
    }

    @Test func aliasesShareTheirCanonicalLogo() {
        #expect(Account("key").logoName == Account("openrouter").logoName)
        #expect(Account("openai").logoName == Account("chatgpt").logoName)
        #expect(Account("anthropic").logoName == Account("claude").logoName)
        #expect(Account("openai:gpt-6").logoName == "openai")
    }

    @Test func compatibleProviderUsesTheConnectorSymbol() {
        let asset = ProviderLogo.asset(for: Account("compatible")) { _ in true }

        #expect(asset == .symbol("powerplug"))
    }

    @Test func missingLogoFallsBackToAMonogram() {
        let present = ProviderLogo.asset(for: Account("groq")) { _ in true }
        let missing = ProviderLogo.asset(for: Account("groq")) { _ in false }

        #expect(present == .image("groq"))
        #expect(missing == .monogram("G"))
    }

    @Test func providerDirectoryResolvesVendorNamesAndAliases() throws {
        for vendor in VendorRegistry.all {
            #expect(ProviderDirectory.accountName(of: vendor.name) == vendor.account)

            let decoded = try decodedVendor(named: vendor.name)
            #expect(ProviderDirectory.account(of: decoded) == Account(vendor.account))
        }

        #expect(ProviderDirectory.accountName(of: "openrouter:model") == "key")
        #expect(ProviderDirectory.accountName(of: "key") == "key")

        let compatible = try decodedVendor(named: "compatible")
        #expect(ProviderDirectory.logoAccount(of: compatible) == Account("compatible"))
    }

    private func decodedVendor(named name: String) throws -> Vendor {
        let json = #"{"name":"\#(name)","key_env":null,"local":false,"usable":false}"#

        return try JSONDecoder().decode(Vendor.self, from: Data(json.utf8))
    }
}
