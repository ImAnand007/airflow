@testable import FreefallCore
import FreefallProtocol
import FreefallSetup
@testable import FreefallUI
import Foundation
import Testing

private let actModeSettings = #""type":"settings","settings":{"language":"en","activation":"hold","#
    + #""hold_key":"right_option","cloud":"auto","account":"key","mode":"act"}"#

private let guideModeSettings = #""type":"settings","settings":{"language":"en","activation":"hold","#
    + #""hold_key":"right_option","cloud":"auto","account":"key","mode":"guide"}"#

private let liveSettings = #""type":"settings","settings":{"language":"en","activation":"hold","#
    + #""hold_key":"right_option","cloud":"auto","account":"key","conversation":"gemini"}"#

private let modelDownload = #""type":"download","name":"model","done":1,"total":2"#

private func panelStatus(_ records: [String]) throws -> CoreStatus {
    var status = CoreStatus()
    for record in records {
        let line = Data("{\"v\":1,\(record)}".utf8)
        status.apply(try #require(try CoreMessage.decode(line: line)))
    }
    return status
}

@MainActor private func makeGuide() -> Guide {
    Guide(setup: Setup(source: .development, root: URL(filePath: "/unused")),
          strings: Strings(language: "en"))
}

@Test @MainActor func thePanelGuidesWhileTheCoreReportsGuidingEvenInActMode() throws {
    let guide = makeGuide()
    guide.status = try panelStatus([
        actModeSettings,
        #""type":"state","value":"acting","guiding":true"#,
        #""type":"action","line":"press","status":"done","description":"Open the menu""#,
    ])

    #expect(PanelPhase(guide) == .guiding)
}

@Test @MainActor func thePanelWorksWhileTheCoreGuidesWithoutSteps() throws {
    let guide = makeGuide()
    guide.status = try panelStatus([
        actModeSettings,
        #""type":"state","value":"acting","guiding":true"#,
    ])

    #expect(PanelPhase(guide) == .working)
}

@Test @MainActor func thePanelGuidesWhenTheSavedModeIsGuide() throws {
    let guide = makeGuide()
    guide.status = try panelStatus([
        guideModeSettings,
        #""type":"state","value":"acting""#,
    ])

    #expect(PanelPhase(guide) == .guiding)
}

@Test @MainActor func aStoppedCoreCanBeStartedWithALiveConversationSaved() throws {
    let guide = makeGuide()
    guide.status = try panelStatus([liveSettings, #""type":"state","value":"stopped""#])

    #expect(!guide.isConversing)
    #expect(PanelPhase(guide) == .resting)
    #expect(PanelPhase(guide).offersToggle)

    guide.status = try panelStatus([liveSettings, #""type":"state","value":"idle""#])

    #expect(guide.isConversing)
    #expect(PanelPhase(guide) == .conversing)
}

@Test @MainActor func aLostCoreIsNotShownAsALiveConversation() async throws {
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    let updates = await session.updates()
    await session.connect()
    for record in [liveSettings, #""type":"state","value":"listening""#] {
        pipe.receive(Data("{\"v\":1,\(record)}".utf8))
    }
    await pipe.close()

    let guide = makeGuide()
    for await status in updates { await guide.update(status, session: session) }

    #expect(PanelPhase(guide) == .resting)
    #expect(PanelLines(guide: guide).subtitle(for: PanelPhase(guide)) == guide.strings.text(.disconnected))
}

@Test(arguments: [("en", "quit", "open it again", "core"), ("es-AR", "salí", "volvé a abrirlo", "núcleo")])
@MainActor func aLostCoreSaysHowToGoOn(_ language: String, _ quit: String, _ reopen: String, _ jargon: String) async {
    let session = CoreSession(transport: MemoryTransport())
    var status = CoreStatus()
    status.finish(.disconnected)
    let guide = Guide(setup: Setup(source: .development, root: URL(filePath: "/unused")),
                      strings: Strings(language: language))
    await guide.update(status, session: session)

    let line = PanelLines(guide: guide).subtitle(for: PanelPhase(guide))

    #expect(line.localizedCaseInsensitiveContains(quit) && line.localizedCaseInsensitiveContains(reopen))
    #expect(!line.localizedCaseInsensitiveContains(jargon))
}

@Test @MainActor func aModelDownloadLeavesListeningAndTheRunningCommandInReach() throws {
    let guide = makeGuide()
    guide.status = try panelStatus([actModeSettings, modelDownload, #""type":"state","value":"idle""#])

    #expect(PanelPhase(guide) == .downloading)
    #expect(PanelPhase(guide).offersToggle)

    guide.status = try panelStatus([actModeSettings, modelDownload, #""type":"state","value":"acting""#])

    #expect(PanelPhase(guide) == .working)

    guide.status = try panelStatus([liveSettings, modelDownload, #""type":"state","value":"listening""#])

    #expect(PanelPhase(guide) == .conversing)
}
