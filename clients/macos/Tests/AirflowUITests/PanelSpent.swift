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

@Test(arguments: [
    (#"","reason":"needs_model""#, "Not done"), (#"""#, "Stopped after 3.2 s"),
])
@MainActor func aRequestThatFailedIsNotSaidToBeDone(_ ending: String, _ line: String) throws {
    let guide = Guide(setup: Setup(source: .development, root: URL(filePath: "/unused")), strings: english)
    let start = ContinuousClock.now
    let error = #"{"v":1,"type":"error","fatal":false,"message":"failed\#(ending)}"#
    guide.status.apply(.state(.acting), at: start)
    guide.status.apply(try #require(try CoreMessage.decode(line: Data(error.utf8))), at: start)
    guide.status.apply(.state(.idle), at: start + .milliseconds(3200))

    #expect(PanelLines(guide: guide).timing == line)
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
