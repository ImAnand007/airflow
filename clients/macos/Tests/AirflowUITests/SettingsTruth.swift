import AirflowProtocol
@testable import AirflowUI
import Foundation
import Testing

private let english = Strings(language: "en")

private func settings(look: Bool, lookAlways: Bool) throws -> AirflowProtocol.Settings {
    let line = #"{"language":"en","activation":"hold","hold_key":"fn","cloud":"auto","account":"key","#
        + #""look":\#(look),"look_always":\#(lookAlways)}"#
    return try JSONDecoder().decode(AirflowProtocol.Settings.self, from: Data(line.utf8))
}

@Test func theRoutinesPageOffersTheVoiceOnlyWhenTheCoreListensForIt() throws {
    let file = URL(filePath: #filePath).deletingLastPathComponent().appending(path: "../../../../data/fast.yaml")
    let shipped = try String(contentsOf: file, encoding: .utf8)

    #expect(shipped.contains("\nroutines:\n  voice: \(RoutineVoice.isOn)\n"))
}

@Test(arguments: [
    (true, true, PictureChoice.everyTurn), (true, false, .whenNeeded), (false, true, .never), (false, false, .never),
])
func thePictureChoiceReadsWhatTheCoreDoesWithTheTwoSavedOnes(_ look: Bool, _ always: Bool, _ choice: PictureChoice) throws {
    #expect(PictureChoice(try settings(look: look, lookAlways: always)) == choice)
}

@Test(arguments: PictureChoice.allCases)
func aPictureChoiceSavesBothValuesSoItReadsBackTheSame(_ choice: PictureChoice) throws {
    let look = try #require(choice.changes.look)
    let always = try #require(choice.changes.lookAlways)

    #expect(PictureChoice(try settings(look: look, lookAlways: always)) == choice)
}

@Test @MainActor func aMonthWithoutABudgetSaysThereIsNoLimit() {
    func card(_ dollars: Double) -> BudgetCard {
        BudgetCard(strings: english, limitDollars: dollars, alertPercent: 80, spent: 1, warned: false, change: {})
    }

    #expect(card(0).title == "No limit · Change" && !card(0).hint.contains("US$"))
    #expect(card(20).title == "US$ 20 · Change" && card(20).hint.contains("US$ 1"))
}
