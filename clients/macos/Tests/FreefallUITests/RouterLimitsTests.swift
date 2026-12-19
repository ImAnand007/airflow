import Foundation
import Testing
@testable import FreefallUI

@Suite("RouterLimits")
struct RouterLimitsTests {
    @Test func unlimitedNullMetadataIsValid() {
        let payload = response([
            "limit": NSNull(),
            "limit_remaining": NSNull(),
            "usage": NSNumber(value: 42)
        ])
        #expect(RouterLimits.evaluate(payload) == .valid)
    }

    @Test func exhaustedUsageIsQuota() {
        let payload = response(["limit": 10, "usage": 10])
        #expect(RouterLimits.evaluate(payload) == .quota)
    }

    @Test func remainingCreditWinsOverUsage() {
        let valid = response(["limit": 10, "limit_remaining": 9])
        let resetValid = response(["limit": 10, "limit_remaining": 3, "usage": 99])
        let exhausted = response(["limit": 10, "limit_remaining": 0, "usage": 1])

        #expect(RouterLimits.evaluate(valid) == .valid)
        #expect(RouterLimits.evaluate(resetValid) == .valid)
        #expect(RouterLimits.evaluate(exhausted) == .quota)
    }

    @Test func malformedMetadataIsRejected() {
        let boolLiteral = response(["limit": true, "usage": 0])
        let boolNumber = response(["limit": NSNumber(value: true), "usage": 0])
        let nonFinite = response(["limit": Double.infinity, "usage": 0])
        let wrongType = response(["limit": "10", "usage": 0])

        #expect(RouterLimits.evaluate(boolLiteral) == .invalid)
        #expect(RouterLimits.evaluate(boolNumber) == .invalid)
        #expect(RouterLimits.evaluate(nonFinite) == .invalid)
        #expect(RouterLimits.evaluate(wrongType) == .invalid)
    }

    @Test func missingOrInvalidMetadataIsRejected() {
        let missingData: [String: Any] = [:]
        let wrongData: [String: Any] = ["data": "unexpected"]
        let missingLimit = response(["usage": 0])
        let missingUsageAndRemaining = response(["limit": 10])
        let unauthorized: [String: Any] = [
            "data": NSNull(), "error": ["code": 401, "message": "Invalid API key"]
        ]

        #expect(RouterLimits.evaluate(missingData) == .failed)
        #expect(RouterLimits.evaluate(wrongData) == .failed)
        #expect(RouterLimits.evaluate(missingLimit) == .invalid)
        #expect(RouterLimits.evaluate(missingUsageAndRemaining) == .invalid)
        #expect(RouterLimits.evaluate(unauthorized) == .invalid)
    }
}

private func response(_ data: [String: Any]) -> [String: Any] {
    ["data": data]
}
