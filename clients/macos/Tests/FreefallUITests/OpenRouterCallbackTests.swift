import Foundation
@testable import FreefallUI
import Testing

@Suite struct OpenRouterCallbackTests {
    @Test func openRouterCallbackURLUsesFreefallSchemeAndRandomStatePath() throws {
        let callbackURL = try RouterCallback.callbackURL(state: "random-state")

        #expect(callbackURL.absoluteString == "freefall://openrouter/auth/random-state")
    }

    @Test func openRouterAuthorizationURLRequestsPKCEAndExactCallback() throws {
        let callbackURL = try RouterCallback.callbackURL(state: "random-state")
        let challenge = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"

        let url = try RouterCallback.authorizationURL(callbackURL: callbackURL, challenge: challenge)
        let components = try #require(URLComponents(url: url, resolvingAgainstBaseURL: false))
        let query = Dictionary(uniqueKeysWithValues: (components.queryItems ?? []).map { ($0.name, $0.value ?? "") })

        #expect(components.scheme == "https")
        #expect(components.host == "openrouter.ai")
        #expect(components.path == "/auth")
        #expect(query == [
            "callback_url": "freefall://openrouter/auth/random-state",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        ])
    }

    @Test func openRouterAcceptsOnlyTheExactCallbackWithCode() throws {
        let expected = "freefall://openrouter/auth/random-state?code=authorization-code"

        let code = try RouterCallback.authorizationCode(
            from: try #require(URL(string: expected)), expectedState: "random-state")

        #expect(code == "authorization-code")
    }

    @Test func openRouterRejectsMismatchedState() {
        let callbackURL = URL(string: "freefall://openrouter/auth/other-state?code=authorization-code")!

        #expect(throws: RouterAuthorizationError.stateMismatch) {
            _ = try RouterCallback.authorizationCode(from: callbackURL, expectedState: "random-state")
        }
    }

    @Test func openRouterRejectsCallbacksThatAreNotExact() {
        let invalidCallbacks = [
            "freefall://openrouter/auth/random-state",
            "freefall://openrouter/auth/random-state?code=",
            "freefall://openrouter/auth/random-state?code=one&code=two",
            "freefall://openrouter/auth/random-state?code=one&extra=two",
            "freefall://openrouter/auth/random-state/extra?code=one",
            "freefall://openrouter/other/random-state?code=one",
            "freefall://other-host/auth/random-state?code=one",
            "https://openrouter/auth/random-state?code=one",
            "freefall://openrouter/auth/?code=one",
            "freefall://openrouter/auth?code=one",
            "freefall://user@openrouter/auth/random-state?code=one",
            "freefall://openrouter:443/auth/random-state?code=one",
            "freefall://openrouter/auth/random-state?code=one#fragment",
        ]

        for address in invalidCallbacks {
            let callbackURL = URL(string: address)!

            #expect(throws: RouterAuthorizationError.invalidCallback) {
                _ = try RouterCallback.authorizationCode(from: callbackURL, expectedState: "random-state")
            }
        }
    }

    @Test func openRouterReportsDeniedAuthorization() {
        let callbackURL = URL(string: "freefall://openrouter/auth/random-state?error=access_denied")!

        #expect(throws: RouterAuthorizationError.authorizationDenied) {
            _ = try RouterCallback.authorizationCode(from: callbackURL, expectedState: "random-state")
        }
    }
}
