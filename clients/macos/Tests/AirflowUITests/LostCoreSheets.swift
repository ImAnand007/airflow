@testable import AirflowCore
import AirflowProtocol
@testable import AirflowUI
import SwiftUI
import Testing

/// The providers page with one of its sheets open, first with a core that answers and then without it.
@MainActor private struct OpenSheet {
    private let guide: Guide
    private let keeper: SheetKeeper
    private let sheet: NSView

    init(_ page: (Guide) throws -> any View) async throws {
        ProviderSamples.connections = [Account.claude.rawValue: .connected]
        guide = try GuideSamples.running()
        keeper = SheetKeeper(AnyView(try page(guide)))
        sheet = try await keeper.sheet()
    }

    func type(_ text: String) async throws {
        let field = try #require(sheet.descendant(NSTextField.self))
        field.stringValue = text
        field.delegate?.controlTextDidChange?(Notification(name: NSControl.textDidChangeNotification, object: field))
        try await keeper.settle()
    }

    /// The rows of the leading and the trailing half of the sheet that losing the core changes.
    func rowsChangedByLosingTheCore() async throws -> [Int] {
        let halves = sheet.bounds.divided(atDistance: sheet.bounds.width / 2, from: .minXEdge)
        let parts = [halves.slice, halves.remainder]
        let running = try parts.map { try Drawing(of: sheet, in: $0) }

        guide.status.finish(.disconnected)
        try await keeper.settle()

        return try zip(running, parts).map { $0.rowsThatDiffer(from: try Drawing(of: sheet, in: $1)) }
    }
}

private extension Guide {
    func vendor(_ name: String) throws -> Vendor { try #require(vendors.first { $0.name == name }) }
}

@MainActor private func makeConnections() -> AccountConnections {
    AccountConnections(keychain: FakeKeychain(), preferences: FakePreferences(), validator: FakeValidator(),
                       cli: FakeCLI(state: .connected), validatesOnSave: true)
}

@Test @MainActor func everyProviderIsTurnedOffOnceTheCoreIsLost() throws {
    ProviderSamples.connections = [Account.claude.rawValue: .connected]

    let running = try Drawing(AnyView(ProvidersPage(guide: try GuideSamples.running())))
    let lost = try Drawing(AnyView(ProvidersPage(guide: try GuideSamples.lost())))

    #expect(running.rowsThatDiffer(from: lost) == 3)
}

@Test @MainActor func aProviderCanStillBeDisconnectedOnceTheCoreIsLost() async throws {
    ProviderSamples.connections = [Account.claude.rawValue: .connected]
    let running = SheetKeeper(AnyView(ProvidersPage(guide: try GuideSamples.running())))
    let lost = SheetKeeper(AnyView(ProvidersPage(guide: try GuideSamples.lost())))
    try await running.settle()

    #expect(running.contextMenuItems()
        == ["Disconnect from Airflow": true, "Connect": true, "Choose model": true])
    #expect(lost.contextMenuItems()
        == ["Disconnect from Airflow": true, "Connect": false, "Choose model": false])
}

@Test @MainActor func anOpenKeySheetCanStillBeCancelledOnceTheCoreIsLost() async throws {
    let open = try await OpenSheet { ProvidersPage(guide: $0, presentation: .key(try $0.vendor("groq"))) }

    #expect(try await open.rowsChangedByLosingTheCore() == [0, 0])
}

@Test @MainActor func aTypedKeyCannotBeSentToACoreThatIsLost() async throws {
    let open = try await OpenSheet { ProvidersPage(guide: $0, presentation: .key(try $0.vendor("groq"))) }
    try await open.type("typed")

    #expect(try await open.rowsChangedByLosingTheCore() == [0, 1])
}

@Test @MainActor func anOpenModelSheetOnlyLosesItsRetryOnceTheCoreIsLost() async throws {
    let open = try await OpenSheet { ProvidersPage(guide: $0, presentation: .models(try $0.vendor("ollama"))) }

    #expect(try await open.rowsChangedByLosingTheCore() == [0, 1])
}

@Test @MainActor func anOpenAccountSheetOnlyLosesTheUseOfATypedKeyOnceTheCoreIsLost() async throws {
    let open = try await OpenSheet {
        ProvidersContent(guide: $0, presentation: .connection(.key), connections: makeConnections())
    }
    try await open.type("typed")

    #expect(try await open.rowsChangedByLosingTheCore() == [0, 1])
}

@Test @MainActor func anOpenAccountSheetOnlyLosesTheUseOfItsSessionOnceTheCoreIsLost() async throws {
    let open = try await OpenSheet {
        ProvidersContent(guide: $0, presentation: .connection(.claude), connections: makeConnections())
    }

    #expect(try await open.rowsChangedByLosingTheCore() == [1, 0])
}
