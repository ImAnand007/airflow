import Foundation
@testable import AirflowUI
import Testing

@Suite struct OpenRouterCallbackTests {
    @Test func openRouterCallbackURLUsesAirflowSchemeAndRandomStatePath() throws {
        let callbackURL = try RouterCallback.callbackURL(state: "random-state")

        #expect(callbackURL.absoluteString == "airflow://openrouter/auth/random-state")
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
            "callback_url": "airflow://openrouter/auth/random-state",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        ])
    }

    @Test func openRouterAcceptsOnlyTheExactCallbackWithCode() throws {
        let expected = "airflow://openrouter/auth/random-state?code=authorization-code"

        let code = try RouterCallback.authorizationCode(
            from: try #require(URL(string: expected)), expectedState: "random-state")

        #expect(code == "authorization-code")
    }

    @Test func openRouterRejectsMismatchedState() {
        let callbackURL = URL(string: "airflow://openrouter/auth/other-state?code=authorization-code")!

        #expect(throws: RouterAuthorizationError.stateMismatch) {
            _ = try RouterCallback.authorizationCode(from: callbackURL, expectedState: "random-state")
        }
    }

    @Test func openRouterRejectsCallbacksThatAreNotExact() {
        let invalidCallbacks = [
            "airflow://openrouter/auth/random-state",
            "airflow://openrouter/auth/random-state?code=",
            "airflow://openrouter/auth/random-state?code=one&code=two",
            "airflow://openrouter/auth/random-state?code=one&extra=two",
            "airflow://openrouter/auth/random-state/extra?code=one",
            "airflow://openrouter/other/random-state?code=one",
            "airflow://other-host/auth/random-state?code=one",
            "https://openrouter/auth/random-state?code=one",
            "airflow://openrouter/auth/?code=one",
            "airflow://openrouter/auth?code=one",
            "airflow://user@openrouter/auth/random-state?code=one",
            "airflow://openrouter:443/auth/random-state?code=one",
            "airflow://openrouter/auth/random-state?code=one#fragment",
        ]

        for address in invalidCallbacks {
            let callbackURL = URL(string: address)!

            #expect(throws: RouterAuthorizationError.invalidCallback) {
                _ = try RouterCallback.authorizationCode(from: callbackURL, expectedState: "random-state")
            }
        }
    }

    @Test func openRouterReportsDeniedAuthorization() {
        let callbackURL = URL(string: "airflow://openrouter/auth/random-state?error=access_denied")!

        #expect(throws: RouterAuthorizationError.authorizationDenied) {
            _ = try RouterCallback.authorizationCode(from: callbackURL, expectedState: "random-state")
        }
    }
}
