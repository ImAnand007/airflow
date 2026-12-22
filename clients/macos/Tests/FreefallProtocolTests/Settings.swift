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

@Test func judgeFieldsDecodeWithTheirDefaultsWhenAbsent() throws {
    let settings = try decodeSettings(legacySettings)

    #expect(settings.judge)
    #expect(settings.judgeModel.isEmpty)
    #expect(settings.lookStrict == false)
    #expect(settings.idleRelease)
    #expect(settings.metrics)
}

@Test func judgeFieldsDecodeWhenPresent() throws {
    let line = #"{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"key","judge":false,"judge_model":"gemini:flash","look_strict":true,"idle_release":false,"metrics":false}"#
    let settings = try decodeSettings(line)

    #expect(settings.judge == false)
    #expect(settings.judgeModel == "gemini:flash")
    #expect(settings.lookStrict)
    #expect(settings.idleRelease == false)
    #expect(settings.metrics == false)
}

@Test func judgeFieldsRoundTripThroughTheWire() throws {
    let line = #"{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"key","judge":false,"judge_model":"gemini:flash","look_strict":true,"idle_release":false,"metrics":false}"#
    let settings = try decodeSettings(line)
    let encoded = try JSONEncoder().encode(settings)
    let decoded = try JSONDecoder().decode(Settings.self, from: encoded)

    #expect(decoded.judge == settings.judge)
    #expect(decoded.judgeModel == settings.judgeModel)
    #expect(decoded.lookStrict == settings.lookStrict)
    #expect(decoded.idleRelease == settings.idleRelease)
    #expect(decoded.metrics == settings.metrics)
    let fields = try #require(JSONSerialization.jsonObject(with: encoded) as? [String: Any])
    #expect(fields["judge"] as? Bool == false)
    #expect(fields["judge_model"] as? String == "gemini:flash")
    #expect(fields["look_strict"] as? Bool == true)
    #expect(fields["idle_release"] as? Bool == false)
    #expect(fields["metrics"] as? Bool == false)
}

@Test func settingsKeepTheShapeForTheJudgeFieldsToo() throws {
    let absent = try encodedFields(try decodeSettings(legacySettings))
    #expect(absent["judge"] == nil && absent["judge_model"] == nil && absent["look_strict"] == nil)
    #expect(absent["idle_release"] == nil && absent["metrics"] == nil)

    let present = try encodedFields(try decodeSettings(
        #"{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"key","judge":false}"#))
    #expect(present["judge"] as? Bool == false)
}

@Test func changesCarryTheJudgeFields() throws {
    var changes = Changes(\.judge, false)
    changes.judgeModel = "gemini:flash"
    changes.lookStrict = true
    changes.idleRelease = false
    changes.metrics = false

    let data = try encode(ClientMessage.settingsSet(changes))
    let fields = try #require(JSONSerialization.jsonObject(with: data) as? [String: Any])
    let patch = try #require(fields["changes"] as? [String: Any])

    #expect(patch["judge"] as? Bool == false)
    #expect(patch["judge_model"] as? String == "gemini:flash")
    #expect(patch["look_strict"] as? Bool == true)
    #expect(patch["idle_release"] as? Bool == false)
    #expect(patch["metrics"] as? Bool == false)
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

@Test func theSpendingLimitReadsTheShippedAmountWhenAbsentAndStaysOutOfTheShape() throws {
    let settings = try decodeSettings(legacySettings)

    #expect(settings.mostUsd == 10)
    #expect(try encodedFields(settings)["most_usd"] == nil)
}

@Test(arguments: [0, 2.5, 1_000]) func theSpendingLimitRoundTripsThroughTheWire(_ dollars: Double) throws {
    let settings = try decodeSettings(settingsLine(spendingLimit: "\(dollars)"))

    #expect(settings.mostUsd == dollars)
    #expect(try encodedFields(settings)["most_usd"] as? Double == dollars)
}

@Test(arguments: ["-1", "1000.5", "true", "\"10\""])
func aSpendingLimitThatIsNotAnAcceptedAmountIsRejected(_ amount: String) {
    #expect(throws: (any Error).self) { try decodeSettings(settingsLine(spendingLimit: amount)) }
}

@Test func aSpendingLimitChangeCarriesOnlyItsField() throws {
    let change = Changes(\.mostUsd, SpendingLimit.none)
    let fields = try #require(JSONSerialization.jsonObject(with: JSONEncoder().encode(change)) as? [String: Any])

    #expect(fields.count == 1)
    #expect(fields["most_usd"] as? Double == 0)
}

@Test func theSkillsThatShipAreOnWhenAbsentAndStayOutOfTheShape() throws {
    let settings = try decodeSettings(legacySettings)

    #expect(settings.shippedSkills)
    #expect(try encodedFields(settings)["shipped_skills"] == nil)
}

@Test func theChoiceAboutTheSkillsThatShipRoundTripsAndRidesAChange() throws {
    let line = #"{"language":"es","activation":"hold","hold_key":"fn","cloud":"auto","account":"key","shipped_skills":false}"#
    let settings = try decodeSettings(line)
    let change = try JSONSerialization.jsonObject(with: JSONEncoder().encode(Changes(\.shippedSkills, false)))

    #expect(settings.shippedSkills == false)
    #expect(try encodedFields(settings)["shipped_skills"] as? Bool == false)
    #expect(change as? [String: Bool] == ["shipped_skills": false])
}

private func settingsLine(spendingLimit: String) -> String {
    #"{"language":"es","activation":"hold","hold_key":"fn","cloud":"auto","account":"key","most_usd":\#(spendingLimit)}"#
}
