import FreefallProtocol
import Foundation
import Testing

private func examples(_ group: String) throws -> [Data] {
    let root = URL(filePath: #filePath).deletingLastPathComponent().appending(path: "../../../..")
    let bytes = try Data(contentsOf: root.appending(path: "protocol/fixtures/messages.json"))
    let groups = try #require(JSONSerialization.jsonObject(with: bytes) as? [String: Any])
    let records = try #require(groups[group] as? [Any])
    return try records.map { example in
        let wrapped = (example as? [String: Any])?["record"]
        return try JSONSerialization.data(withJSONObject: wrapped ?? example, options: .fragmentsAllowed)
    }
}

@Test func legacyVoicePreferencesAreIgnoredWithoutLosingOtherSettings() throws {
    let legacy = #"{"language":"es","activation":"hold","hold_key":"fn","cloud":"off","account":"none","speak_answers":true,"background":true}"#
    let settings = try JSONDecoder().decode(Settings.self, from: Data(legacy.utf8))
    let encoded = try JSONEncoder().encode(settings)

    #expect(settings.background && settings.cloud == .off && settings.holdKey == .fn)
    #expect(!String(decoding: encoded, as: UTF8.self).contains("speak_answers"))
}

@Test func commandsKeepEveryField() throws {
    for line in try examples("client_to_core") {
        let command = try #require(try ClientMessage.decode(line: line))
        let encoded = try encode(command)
        #expect(try ClientMessage.decode(line: encoded) == command)
        let original = try JSONSerialization.jsonObject(with: line) as? NSDictionary
        #expect(try JSONSerialization.jsonObject(with: encoded) as? NSDictionary == original)
    }
}

@Test func eventsMatchTheirWireTags() throws {
    for line in try examples("core_to_client") {
        let event = try #require(try CoreMessage.decode(line: line))
        let fields = try #require(JSONSerialization.jsonObject(with: line) as? [String: Any])
        #expect(event.type == fields["type"] as? String)
        let encoded = try encode(event)
        #expect(try CoreMessage.decode(line: encoded) == event)
        #expect(try JSONSerialization.jsonObject(with: encoded) as? NSDictionary == fields as NSDictionary)
    }
}

@Test func textMarksKeepTheirShape() throws {
    let line = #"{"v":1,"type":"overlay","op":"draw","shape":"text","label":"A","frame":[1,2,3,4]}"#
    let event = try #require(try CoreMessage.decode(line: Data(line.utf8)))
    let fields = try #require(JSONSerialization.jsonObject(with: encode(event)) as? [String: Any])
    #expect(fields["shape"] as? String == "text")
}

@Test func recordsOfAnUnknownTypeAreSkipped() throws {
    for line in try examples("ignored") {
        #expect(try ClientMessage.decode(line: line) == nil)
        #expect(try CoreMessage.decode(line: line) == nil)
    }
}

@Test func unknownFieldsAreReadAsIfTheyWereNotThere() throws {
    let root = URL(filePath: #filePath).deletingLastPathComponent().appending(path: "../../../..")
    let bytes = try Data(contentsOf: root.appending(path: "protocol/fixtures/messages.json"))
    let groups = try #require(JSONSerialization.jsonObject(with: bytes) as? [String: Any])
    let pairs = try #require(groups["tolerated"] as? [[String: Any]])
    #expect(!pairs.isEmpty)
    for pair in pairs {
        let record = try JSONSerialization.data(withJSONObject: try #require(pair["record"]))
        let plain = try JSONSerialization.data(withJSONObject: try #require(pair["as"]))
        let asCore = try CoreMessage.decode(line: plain)
        let asClient = try ClientMessage.decode(line: plain)
        #expect(asCore != nil || asClient != nil)
        #expect(try CoreMessage.decode(line: record) == asCore)
        #expect(try ClientMessage.decode(line: record) == asClient)
    }
}

@Test func rejectsInvalidRecords() throws {
    var lines = try examples("rejected")
    lines += [Data(#"{"type":"start","v":1.0}"#.utf8), Data(repeating: 32, count: 1_048_577)]
    lines.append(Data(#"{"v":1,"type":"overlay","op":"note","text":"x","ms":null}"#.utf8))
    for line in lines {
        #expect(throws: ProtocolError.self) {
            _ = try ClientMessage.decode(line: line)
            _ = try CoreMessage.decode(line: line)
        }
    }
}

@Test func framesBytesBeforeDecodingUnicode() throws {
    var framer = LineFramer()
    #expect(try framer.append(Data([0xc3])).isEmpty)
    #expect(try framer.append(Data([0xa1, 10, 65, 10, 66])) == [Data("á".utf8), Data([65])])
    #expect(throws: ProtocolError.self) { try framer.append(Data(repeating: 32, count: 1_048_576)) }
}

@Test func stateKeepsPrivacyAndBackground() throws {
    let line = #"{"v":1,"type":"state","value":"acting","private":true,"background":{"app":"Google Chrome"}}"#
    let event = try #require(try CoreMessage.decode(line: Data(line.utf8)))
    let encoded = try encode(event)
    let fields = try #require(JSONSerialization.jsonObject(with: encoded) as? NSDictionary)
    let original = try #require(JSONSerialization.jsonObject(with: Data(line.utf8)) as? NSDictionary)

    #expect(fields == original)
    #expect(event == .state(Activity(.acting, private: true, background: Background(app: "Google Chrome"))))
}

@Test func anOlderCoreKeepsTheShippedSettingsDefaults() throws {
    let line = #"{"v":1,"type":"settings","settings":{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"key"}}"#
    let event = try #require(try CoreMessage.decode(line: Data(line.utf8)))
    guard case .settings(let settings) = event else { return }
    #expect(settings.background == false && settings.showTargets == true)
    #expect(settings.look == false)
    #expect(settings.browserCommands == false)
    #expect(settings.privateApps.isEmpty && settings.privateSites.isEmpty)
}

@Test func lookIsReadWhenPresentAndRidesAChange() throws {
    let without = #"{"v":1,"type":"settings","settings":{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"key"}}"#
    let absent = try #require(try CoreMessage.decode(line: Data(without.utf8)))
    guard case .settings(let off) = absent else { return }
    #expect(off.look == false)

    let with = #"{"v":1,"type":"settings","settings":{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"key","look":true}}"#
    let present = try #require(try CoreMessage.decode(line: Data(with.utf8)))
    guard case .settings(let on) = present else { return }
    #expect(on.look == true)

    let change = try encode(ClientMessage.settingsSet(Changes(\.look, true)))
    let fields = try #require(JSONSerialization.jsonObject(with: change) as? [String: Any])
    #expect((fields["changes"] as? [String: Any])?["look"] as? Bool == true)
}

@Test func browserCommandsDecodeFromTheWireAndRideAChange() throws {
    let off = #"{"v":1,"type":"settings","settings":{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"key"}}"#
    let absent = try #require(try CoreMessage.decode(line: Data(off.utf8)))
    guard case .settings(let defaults) = absent else { Issue.record("Expected legacy settings"); return }
    #expect(defaults.browserCommands == false)

    let on = #"{"v":1,"type":"settings","settings":{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"key","browser_commands":true}}"#
    let present = try #require(try CoreMessage.decode(line: Data(on.utf8)))
    guard case .settings(let enabled) = present else { Issue.record("Expected updated settings"); return }
    #expect(enabled.browserCommands == true)

    let encodedSettings = try JSONSerialization.jsonObject(with: JSONEncoder().encode(enabled)) as? [String: Any]
    #expect(encodedSettings?["browser_commands"] as? Bool == true)

    let change = try encode(ClientMessage.settingsSet(Changes(\.browserCommands, true)))
    let fields = try #require(JSONSerialization.jsonObject(with: change) as? [String: Any])
    #expect((fields["changes"] as? [String: Any])?["browser_commands"] as? Bool == true)
}

@Test func anActionKeepsWhatThePanelShows() throws {
    let line = #"{"v":1,"type":"action","line":"press","status":"done","description":"Pressing “Send”","app":"Mail","step":2,"of":3}"#
    let event = try #require(try CoreMessage.decode(line: Data(line.utf8)))
    let encoded = try encode(event)

    #expect(try JSONSerialization.jsonObject(with: encoded) as? NSDictionary
        == JSONSerialization.jsonObject(with: Data(line.utf8)) as? NSDictionary)
}

@Test func anActionKeepsItsRepetitionCount() throws {
    let line = #"{"v":1,"type":"action","line":"press","status":"done","app":"Preview","count":5}"#
    let event = try #require(try CoreMessage.decode(line: Data(line.utf8)))
    let encoded = try encode(event)

    #expect(try JSONSerialization.jsonObject(with: encoded) as? NSDictionary
        == JSONSerialization.jsonObject(with: Data(line.utf8)) as? NSDictionary)
}

@Test func aLookedRecordCarriesTheAppAndTheKindOfPicture() throws {
    let line = #"{"v":1,"type":"looked","app":"Figma","surface":true}"#
    let event = try #require(try CoreMessage.decode(line: Data(line.utf8)))
    let encoded = try encode(event)

    #expect(event == .looked(Looked(app: "Figma", surface: true)))
    #expect(try JSONSerialization.jsonObject(with: encoded) as? NSDictionary
        == JSONSerialization.jsonObject(with: Data(line.utf8)) as? NSDictionary)
}

@Test func aRecordOfATypeNewerThanLookedIsStillSkipped() throws {
    let line = #"{"v":1,"type":"glanced","app":"Figma","surface":true}"#

    #expect(try CoreMessage.decode(line: Data(line.utf8)) == nil)
}

@Test func permissionsDecodeInputMonitoringFromTheAutomationField() throws {
    let denied = #"{"v":1,"type":"permissions","accessibility":"granted","microphone":"granted","screen_recording":"granted","automation":"denied"}"#
    let granted = #"{"v":1,"type":"permissions","accessibility":"granted","microphone":"granted","screen_recording":"granted","automation":"granted"}"#

    let deniedEvent = try #require(try CoreMessage.decode(line: Data(denied.utf8)))
    let grantedEvent = try #require(try CoreMessage.decode(line: Data(granted.utf8)))
    guard case .permissions(let deniedPermissions) = deniedEvent,
          case .permissions(let grantedPermissions) = grantedEvent else {
        Issue.record("permissions records did not decode")
        return
    }

    #expect(deniedPermissions.automation == .denied)
    #expect(grantedPermissions.automation == .granted)
}
