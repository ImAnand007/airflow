import Foundation
import Testing
@testable import FreefallUI

@Suite("CodexStatusParser")
struct CodexStatusTests {
    @Test func mapsChatGPTStatusFromStandardOutputToConnected() {
        let result = makeResult(stdout: "Logged in using ChatGPT\n")
        #expect(CodexStatusParser.parse(result) == .connected)
    }

    @Test func mapsChatGPTStatusFromStderrWithWarningANSIAndMixedCase() {
        let stderr = "\u{001B}[33mwarning: fallback config\u{001B}[0m\n"
            + " \u{001B}[32mLoGgEd In UsInG cHaTgPt\u{001B}[0m \n"
        let result = makeResult(stderr: stderr)
        #expect(CodexStatusParser.parse(result) == .connected)
    }

    @Test func ignoresChatGPTWordingInsideWarning() {
        let result = makeResult(stderr: "warning: Logged in using ChatGPT\n")
        #expect(CodexStatusParser.parse(result) == .failed)
    }

    @Test func ignoresChatGPTWordingInsideURL() {
        let result = makeResult(
            stdout: "https://example.com/Logged in using ChatGPT\n"
        )
        #expect(CodexStatusParser.parse(result) == .failed)
    }

    @Test func rejectsChatGPTStatusWhenExitCodeIsNonZero() {
        let result = makeResult(
            exitCode: 1,
            stdout: "Logged in using ChatGPT\n"
        )
        #expect(CodexStatusParser.parse(result) == .failed)
    }

    @Test func distinguishesAPIKeysFromUnknownSessions() {
        let apiKey = makeResult(stdout: "Logged in using an API key\n")
        let generic = makeResult(stderr: "Logged in somehow\n")
        #expect(CodexStatusParser.parse(apiKey) == .signedOut)
        #expect(CodexStatusParser.parse(generic) == .unverified)
    }

    @Test func mapsLoggedOutStatusesToSignedOut() {
        let notLoggedIn = makeResult(stdout: "Not logged in\n")
        let loggedOut = makeResult(exitCode: 1, stderr: "Logged out\n")
        #expect(CodexStatusParser.parse(notLoggedIn) == .signedOut)
        #expect(CodexStatusParser.parse(loggedOut) == .signedOut)
        #expect(CodexStatusParser.parse(makeResult(exitCode: 143, stderr: "Logged out")) == .failed)
    }

    @Test func mapsUnknownOutputToFailed() {
        let result = makeResult(stdout: "unknown output\n")
        #expect(CodexStatusParser.parse(result) == .failed)
    }

    private func makeResult(
        exitCode: Int32 = 0,
        stdout: String = "",
        stderr: String = ""
    ) -> CommandResult {
        CommandResult(
            exitCode: exitCode,
            standardOutput: Data(stdout.utf8),
            standardError: Data(stderr.utf8)
        )
    }
}
