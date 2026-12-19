import Foundation
@testable import FreefallUI
import Testing

@Suite struct OpenRouterPKCETests {
    @Test func openRouterPKCEChallengeMatchesRFC7636Vector() {
        let verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
        let expected = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"

        #expect(RouterPKCE.challenge(for: verifier) == expected)
    }

    @Test func openRouterPKCEGeneratesVerifierFromSecureRandomAndHashesIt() throws {
        let bytes = Data((0..<32).map { UInt8($0) })
        let random = OpenRouterFakeRandom(outputs: [bytes])

        let pkce = try RouterPKCE.generate(random: random)

        #expect(pkce.verifier == "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8")
        #expect(pkce.challenge == RouterPKCE.challenge(for: pkce.verifier))
        #expect(random.requestedCounts == [32])
    }

    @Test func openRouterPKCEStateIsURLSafeRandom() throws {
        let bytes = Data((32..<64).map { UInt8($0) })
        let random = OpenRouterFakeRandom(outputs: [bytes])

        let state = try RouterPKCE.state(random: random)

        #expect(state == "ICEiIyQlJicoKSorLC0uLzAxMjM0NTY3ODk6Ozw9Pj8")
        #expect(!state.contains("="))
        #expect(!state.contains("+"))
        #expect(!state.contains("/"))
        #expect(random.requestedCounts == [32])
    }

    @Test func openRouterPKCEPropagatesSecureRandomFailure() {
        let random = OpenRouterFailingRandom()

        #expect(throws: RouterAuthorizationError.secureRandomFailed) {
            _ = try RouterPKCE.generate(random: random)
        }
    }
}
