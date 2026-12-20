import FreefallCore
import FreefallProtocol
import FreefallSetup
@testable import FreefallUI
import Foundation
import Testing

private let actModeSettings = #""type":"settings","settings":{"language":"en","activation":"hold","#
    + #""hold_key":"right_option","cloud":"auto","account":"key","mode":"act"}"#

private let guideModeSettings = #""type":"settings","settings":{"language":"en","activation":"hold","#
    + #""hold_key":"right_option","cloud":"auto","account":"key","mode":"guide"}"#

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
