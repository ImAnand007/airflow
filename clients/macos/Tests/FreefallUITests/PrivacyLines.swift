import FreefallProtocol
@testable import FreefallUI
import Foundation
import Testing

private func settings(conversation: String, lookAlways: Bool = true) throws -> FreefallProtocol.Settings {
    let line = #"{"language":"en","activation":"hold","hold_key":"right_option","cloud":"off","account":"none","# +
        #""conversation":"\#(conversation)","look_always":\#(lookAlways)}"#
    return try JSONDecoder().decode(FreefallProtocol.Settings.self, from: Data(line.utf8))
}

private func mention(_ lines: [Phrase], _ english: String, _ spanish: String) -> Bool {
    lines.contains {
        $0.en.localizedCaseInsensitiveContains(english) && $0.es.localizedCaseInsensitiveContains(spanish)
    }
}

@Test(arguments: ["gemini", "openai"])
func aLiveConversationListsTheVoiceAmongWhatLeaves(_ conversation: String) throws {
    let saved = try settings(conversation: conversation)

    for hasPlanner in [true, false] {
        let lines = PrivacyLines(saved, hasPlanner: hasPlanner)

        #expect(mention(lines.leaves, "your voice", "tu voz"))
        #expect(mention(lines.leaves, "when it changes", "cuando cambia"))
        #expect(!mention(lines.leaves, "nothing leaves", "nada sale"))
        #expect(!mention(lines.stays, "your voice", "tu voz"))
    }
}

@Test func aLiveConversationThatDoesNotAlwaysLookSendsNoPicture() throws {
    let lines = PrivacyLines(try settings(conversation: "gemini", lookAlways: false), hasPlanner: false)

    #expect(!mention(lines.leaves, "picture", "imagen"))
}

@Test func withoutAConversationTheVoiceStaysHere() throws {
    let saved = try settings(conversation: "off")

    #expect(mention(PrivacyLines(saved, hasPlanner: false).leaves, "nothing leaves", "nada sale"))
    #expect(mention(PrivacyLines(saved, hasPlanner: true).stays, "your voice", "tu voz"))
    #expect(!mention(PrivacyLines(saved, hasPlanner: true).leaves, "your voice", "tu voz"))
}
