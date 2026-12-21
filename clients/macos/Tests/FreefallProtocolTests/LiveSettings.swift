import FreefallProtocol
import Foundation
import Testing

private let legacyLiveSettings = #"""
{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"key","conversation":"gemini"}
"""#

private let failedLiveSettings = #"""
{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"key","conversation":"gemini","conversation_failed":true}
"""#

private func decodeLiveSettings(_ line: String) throws -> Settings {
    try JSONDecoder().decode(Settings.self, from: Data(line.utf8))
}

private func encodedLiveFields(_ settings: Settings) throws -> [String: Any] {
    let data = try JSONEncoder().encode(settings)
    return try #require(JSONSerialization.jsonObject(with: data) as? [String: Any])
}

@Test func conversationFailureDefaultsFalseAndIsOmittedWhenAbsent() throws {
    let settings = try decodeLiveSettings(legacyLiveSettings)
    let fields = try encodedLiveFields(settings)

    #expect(!settings.conversationFailed)
    #expect(settings.isConversationActive)
    #expect(fields["conversation_failed"] == nil)
}

@Test func conversationFailureDecodesAndRoundTripsWhenPresent() throws {
    let settings = try decodeLiveSettings(failedLiveSettings)
    let fields = try encodedLiveFields(settings)
    let roundTripped = try decodeLiveSettings(String(decoding: JSONEncoder().encode(settings), as: UTF8.self))

    #expect(settings.conversationFailed)
    #expect(!settings.isConversationActive)
    #expect(fields["conversation_failed"] as? Bool == true)
    #expect(roundTripped.conversationFailed)
}

@Test func conversationFailureStaysOutOfChanges() throws {
    let changes = Changes(\.conversation, Conversation.openai)
    let data = try encode(ClientMessage.settingsSet(changes))
    let fields = try #require(JSONSerialization.jsonObject(with: data) as? [String: Any])
    let patch = try #require(fields["changes"] as? [String: Any])

    #expect(patch["conversation"] as? String == "openai")
    #expect(patch["conversation_failed"] == nil)
}
