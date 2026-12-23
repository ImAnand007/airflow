import AirflowProtocol
@testable import AirflowUI
import Foundation
import Testing

private func settings(conversation: String, lookAlways: Bool = true) throws -> AirflowProtocol.Settings {
    let line = #"{"language":"en","activation":"hold","hold_key":"right_option","cloud":"off","account":"none","# +
        #""conversation":"\#(conversation)","look_always":\#(lookAlways)}"#
    return try JSONDecoder().decode(AirflowProtocol.Settings.self, from: Data(line.utf8))
}

private func mention(_ lines: [Phrase], _ english: String, _ spanish: String) -> Bool {
    lines.contains {
        $0.en.localizedCaseInsensitiveContains(english) && $0.es.localizedCaseInsensitiveContains(spanish)
    }
}

@Test(arguments: ["gemini", "openai"])
func aLiveConversationListsTheVoiceAmongWhatLeaves(_ conversation: String) throws {
    let saved = try settings(conversation: conversation)

    for planner in [PlannerReach.textAndPictures, .nowhere] {
        let lines = PrivacyLines(saved, planner: planner)

        #expect(mention(lines.leaves, "your voice", "tu voz"))
        #expect(mention(lines.leaves, "when it changes", "cuando cambia"))
        #expect(!mention(lines.leaves, "nothing leaves", "nada sale"))
        #expect(!mention(lines.stays, "your voice", "tu voz"))
    }
}

@Test func aLiveConversationThatDoesNotAlwaysLookSendsNoPicture() throws {
    let lines = PrivacyLines(try settings(conversation: "gemini", lookAlways: false), planner: .nowhere)

    #expect(!mention(lines.leaves, "picture", "imagen"))
}

@Test func withoutAConversationTheVoiceStaysHere() throws {
    let saved = try settings(conversation: "off")

    #expect(mention(PrivacyLines(saved, planner: .nowhere).leaves, "nothing leaves", "nada sale"))
    #expect(mention(PrivacyLines(saved, planner: .textAndPictures).stays, "your voice", "tu voz"))
    #expect(!mention(PrivacyLines(saved, planner: .textAndPictures).leaves, "your voice", "tu voz"))
}

@Test(arguments: [
    (Account.none, PlannerReach.nowhere), (Account("ollama:some-model"), .nowhere), (Account("local"), .nowhere),
    (.claude, .text), (.chatgpt, .text), (.key, .textAndPictures), (Account("openai:gpt-6"), .textAndPictures),
    (.auto, .textAndPictures),
])
func whatLeavesFollowsTheAccount(_ planner: Account, _ reach: PlannerReach) {
    #expect(PlannerReach(planner) == reach)
}

@Test func aSubscriptionGetsTextAndNoPicture() throws {
    let lines = PrivacyLines(try settings(conversation: "off"), planner: .text)

    #expect(mention(lines.leaves, "your request", "tu pedido"))
    #expect(!mention(lines.leaves, "picture", "imagen"))
}
