import FreefallProtocol
import Foundation
import Testing

private let legacySettings = #"""
{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"key"}
"""#

private func decodeSettings(_ line: String) throws -> Settings {
    try JSONDecoder().decode(Settings.self, from: Data(line.utf8))
}

private func encodedFields(_ settings: Settings) throws -> [String: Any] {
    let data = try JSONEncoder().encode(settings)
    return try #require(JSONSerialization.jsonObject(with: data) as? [String: Any])
}

@Test func newSettingsFieldsDecodeWithTheirDefaultsWhenAbsent() throws {
    let settings = try decodeSettings(legacySettings)

    #expect(settings.mode == .act)
    #expect(settings.speakReplies)
    #expect(settings.conversation == .off)
    #expect(settings.lookAlways)
}

@Test func newSettingsFieldsDecodeWhenPresent() throws {
    let line = #"{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"key","mode":"guide","speak_replies":false,"conversation":"openai","look_always":false}"#
    let settings = try decodeSettings(line)

    #expect(settings.mode == .guide)
    #expect(settings.speakReplies == false)
    #expect(settings.conversation == .openai)
    #expect(settings.lookAlways == false)
}

@Test func settingsKeepTheShapeOfTheCoreThatSentThem() throws {
    let absent = try encodedFields(try decodeSettings(legacySettings))
    #expect(absent["mode"] == nil && absent["speak_replies"] == nil)
    #expect(absent["conversation"] == nil && absent["look_always"] == nil)

    let present = try encodedFields(try decodeSettings(
        #"{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"key","mode":"guide"}"#))
    #expect(present["mode"] as? String == "guide")
}

@Test func changesCarryTheNewFields() throws {
    var changes = Changes(\.mode, Mode.guide)
    changes.speakReplies = false
    changes.conversation = .gemini
    changes.lookAlways = true

    let data = try encode(ClientMessage.settingsSet(changes))
    let fields = try #require(JSONSerialization.jsonObject(with: data) as? [String: Any])
    let patch = try #require(fields["changes"] as? [String: Any])

    #expect(patch["mode"] as? String == "guide")
    #expect(patch["speak_replies"] as? Bool == false)
    #expect(patch["conversation"] as? String == "gemini")
    #expect(patch["look_always"] as? Bool == true)
}

@Test func anyVendorAccountDecodesAndRidesAChange() throws {
    let line = #"{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"openai:gpt-6"}"#
    let settings = try decodeSettings(line)
    #expect(settings.account == Account("openai:gpt-6"))

    let change = try encode(ClientMessage.settingsSet(Changes(\.account, Account("openai"))))
    let fields = try #require(JSONSerialization.jsonObject(with: change) as? [String: Any])
    #expect((fields["changes"] as? [String: Any])?["account"] as? String == "openai")
}

@Test func aKnownVendorAccountDecodesButAnUnknownAccountIsRejected() throws {
    let local = try decodeSettings(
        #"{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"local"}"#)
    #expect(local.account == Account("local"))

    let record = Data(#"{"v":1,"type":"settings_set","changes":{"account":"bogus"}}"#.utf8)
    #expect(throws: ProtocolError.self) { _ = try ClientMessage.decode(line: record) }
}
