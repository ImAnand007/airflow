import AirflowCore
import AirflowProtocol
import AirflowSetup
@testable import AirflowUI
import Foundation
import Testing

private let english = Strings(language: "en")
private let spanish = Strings(language: "es-AR")

@MainActor private func timing(_ ending: Activity, _ strings: Strings) -> String {
    let guide = Guide(setup: Setup(source: .development, root: URL(filePath: "/unused")), strings: strings)
    let start = ContinuousClock.now
    guide.status.apply(.state(.acting), at: start)
    guide.status.apply(.state(ending), at: start + .milliseconds(3200))
    return PanelLines(guide: guide).timing
}

@Test @MainActor func aCloudTaskThatEndsWithoutAnAnswerNeverReadsAsDoneWithoutAModel() {
    let spent = Spent(model: "deepseek/deepseek-v4.1-flash-1214:nitro", costUsd: 0.0125)

    #expect(timing(Activity(.idle, spent: spent), english) == "Done in 3.2 s · DeepSeek V4.1 Flash · US$ 0.01")
    #expect(timing(Activity(.idle, spent: spent), spanish) == "Hecho en 3,2 s · DeepSeek V4.1 Flash · US$ 0,01")
}

@Test @MainActor func aCommandTheCoreSaysNothingAboutShowsOnlyItsTime() {
    #expect(timing(Activity(.idle), english) == "Done in 3.2 s")
    #expect(timing(Activity(.idle), spanish) == "Hecho en 3,2 s")
}

private let start = ContinuousClock.now

/// The panel's line after the core said these messages, one second apart, the first at the start of the command.
@MainActor private func timing(after messages: CoreMessage...) -> String {
    let guide = Guide(setup: Setup(source: .development, root: URL(filePath: "/unused")), strings: english)
    for (second, message) in messages.enumerated() {
        guide.status.apply(message, at: start + .seconds(second))
    }
    return PanelLines(guide: guide).timing
}

private func failure(_ message: String, reason: String? = nil) throws -> CoreMessage {
    let ending = reason.map { #","reason":"\#($0)""# } ?? ""
    let line = #"{"v":1,"type":"error","fatal":false,"message":"\#(message)"\#(ending)}"#
    return try #require(try CoreMessage.decode(line: Data(line.utf8)))
}

@Test @MainActor func aRequestThatFailedIsNotSaidToBeDone() throws {
    let halted = try failure("the scroll was interrupted")
    let unplanned = try failure("this goal needs a planner", reason: "needs_model")
    let failed = CoreMessage.state(Activity(.idle, failed: true))

    #expect(timing(after: .state(.acting), halted, failed) == "Stopped after 2.0 s")
    #expect(timing(after: .state(.acting), unplanned, failed) == "Not done")
    #expect(timing(after: .state(.acting), failed) == "Stopped after 1.0 s")
}

@Test(arguments: ["the browser did not accept the address in its open tab", "another command is already running"])
@MainActor func anErrorInTheMiddleOfACommandThatEndsWellDoesNotStopIt(_ message: String) throws {
    #expect(timing(after: .state(.acting), try failure(message), .state(.idle)) == "Done in 2.0 s")
}

@Test @MainActor func anErrorThatComesLaterDoesNotChangeHowTheCommandEnded() throws {
    let later = try failure("what was learned could not be saved")
    let unplanned = try failure("this goal needs a planner", reason: "needs_model")
    let failed = CoreMessage.state(Activity(.idle, failed: true))

    #expect(timing(after: .state(.acting), .state(.idle), later) == "Done in 1.0 s")
    #expect(timing(after: .state(.acting), unplanned, failed, later, .state(.idle)) == "Not done")
    #expect(timing(after: .state(.acting), failed, .state(.acting), .state(.idle)) == "Done in 1.0 s")
}

@Test @MainActor func aRequestThatEndedAtItsLimitTellsWhatItSpent() throws {
    let ending = Activity(.idle, spent: Spent(model: "some-model", costUsd: 10.02), failed: true)

    #expect(timing(after: .state(.acting), try failure("the spending limit was reached"), .state(ending))
        == "Stopped after 2.0 s · some-model · US$ 10.02")
}

@Test(arguments: [
    (Spent(model: "maker/some-model", costUnknown: true), "some-model · cost unknown"),
    (Spent(model: "some-model", costUsd: 0.5, costUnknown: true), "some-model · at least US$ 0.5"),
    (Spent(model: "some-model", costUsd: 0.0004), "some-model · less than US$ 0.01"),
    (Spent(model: "some-model"), "some-model"),
])
func aCostIsToldAsFarAsItIsKnown(_ spent: Spent, _ line: String) {
    #expect(english.spent(spent) == line)
}

@Test func whatACommandSpentIsForgottenWhenTheNextOneStarts() {
    var status = CoreStatus()
    status.apply(.state(.acting))
    status.apply(.state(Activity(.idle, spent: Spent(model: "some-model", costUsd: 1))))
    status.apply(.state(.idle))
    #expect(status.spent?.costUsd == 1)

    status.apply(.state(.listening))
    #expect(status.spent == nil)
}
