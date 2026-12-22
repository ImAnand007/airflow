import Foundation
import FreefallCore
import FreefallProtocol
import FreefallSetup
@testable import FreefallUI
import Testing

@Test func whatAFileCameToIsSaidOnlyBesideItsOwnButton() {
    let sharing = LearnedSharing.done(.importing, skills: 2)

    #expect(LearnedWording.status(sharing, of: .importing) == Phrase("2 skills added", "Sumé 2 habilidades"))
    #expect(LearnedWording.status(sharing, of: .exporting) == nil)
    #expect(LearnedWording.status(.idle, of: .exporting) == nil)
}

@Test func oneSkillAndNoneAreWordedOnTheirOwn() {
    #expect(LearnedWording.status(.done(.exporting, skills: 1), of: .exporting)
        == Phrase("1 skill exported", "Exporté 1 habilidad"))
    #expect(LearnedWording.status(.done(.importing, skills: 0), of: .importing)
        == Phrase("Nothing new in it", "No trajo nada nuevo"))
}

@Test func theSkillsThatShipAreCountedOnlyWhileTheyAreOn() throws {
    let told = try learned(#""apps":[],"shipped":12"#)

    #expect(LearnedWording.shipped(told, isOn: true) == Phrase("12 skills", "12 habilidades"))
    #expect(LearnedWording.shipped(told, isOn: false) == nil)
}

@Test func aCoreThatDoesNotCountTheSkillsThatShipLeavesTheNumberOut() throws {
    #expect(LearnedWording.shipped(try learned(#""apps":[]"#), isOn: true) == nil)
    #expect(LearnedWording.shipped(nil, isOn: true) == nil)
}

@Test func theLearnedPageIsFoundByWhatItDoes() {
    #expect(SettingsPage.learned.matches("export", strings: Strings(language: "en")))
    #expect(SettingsPage.learned.matches("habilidades", strings: Strings(language: "es")))
    #expect(SettingsPage.learned.matches("ready-made", strings: Strings(language: "en")))
    #expect(SettingsPage.learned.matches("incluidas", strings: Strings(language: "es")))
}

@Test(.timeLimit(.minutes(1))) @MainActor func theGuideSendsOneFileAtATimeOnceTheCoreIsReady() async throws {
    let setup = Setup(source: .development, root: URL(filePath: "/unused"))
    let guide = Guide(setup: setup, strings: Strings(language: "es-AR"))
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    await session.connect()
    let file = URL(filePath: "/Mis habilidades.yaml")
    await guide.update(CoreStatus(), session: session)
    await guide.shareLearned(.exporting, file: file)
    #expect(guide.status.learnedSharing == .idle)

    var ready = CoreStatus()
    let settings = #"{"language":"es","activation":"hold","hold_key":"right_option","cloud":"off","account":"none"}"#
    let accounts = #"{"claude":false,"chatgpt":false,"key":false}"#
    let greeting = #"{"v":1,"type":"ready","core_version":"1","languages":["es"],"#
        + #""settings":\#(settings),"accounts":\#(accounts)}"#
    ready.apply(try #require(try CoreMessage.decode(line: Data(greeting.utf8))))
    await guide.update(ready, session: session)
    await guide.shareLearned(.exporting, file: file)
    await guide.shareLearned(.importing, file: file)

    #expect(guide.status.learnedSharing == .running(.exporting))
    let commands = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(commands.filter { $0 == .learnedExport(SharedFile(path: "/Mis habilidades.yaml")) }.count == 1)
    #expect(!commands.contains(.learnedImport(SharedFile(path: "/Mis habilidades.yaml"))))
    await pipe.close()
}

private func learned(_ fields: String) throws -> Learned {
    try JSONDecoder().decode(Learned.self, from: Data(#"{"file":"/world.yaml",\#(fields)}"#.utf8))
}
