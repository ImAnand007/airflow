import AirflowCore
import AirflowProtocol
import AirflowSetup
@testable import AirflowUI
import SwiftUI
import Testing

/// One view, and how many of its rows of controls ask something of the core.
private struct CoreControls: CustomTestStringConvertible, Sendable {
    let testDescription: String
    let rowsThatNeedTheCore: Int
    let view: @MainActor @Sendable (Guide) -> AnyView

    static let all = [
        CoreControls(testDescription: "language", rowsThatNeedTheCore: 1) { guide in
            AnyView(guide.status.settings.map { LanguageRow(guide: guide, settings: $0, last: true) })
        },
        CoreControls(testDescription: "hold key", rowsThatNeedTheCore: 1) { guide in
            AnyView(guide.status.settings.map { HoldKeyRow(guide: guide, settings: $0) })
        },
        CoreControls(testDescription: "behavior", rowsThatNeedTheCore: 5) { AnyView(BehaviorPage(guide: $0)) },
        CoreControls(testDescription: "screen", rowsThatNeedTheCore: 3) { AnyView(ScreenPage(guide: $0)) },
        CoreControls(testDescription: "live conversation", rowsThatNeedTheCore: 2) { AnyView(LivePage(guide: $0)) },
        CoreControls(testDescription: "shipped skills", rowsThatNeedTheCore: 1) { AnyView(ShippedSection(guide: $0)) },
        CoreControls(testDescription: "history", rowsThatNeedTheCore: 1) { AnyView(PrivacyHistory(guide: $0)) },
        CoreControls(testDescription: "models", rowsThatNeedTheCore: 1) { AnyView(ModelLibrary(guide: $0)) },
        CoreControls(testDescription: "usage", rowsThatNeedTheCore: 1) {
            AnyView(UsageSettings(guide: $0, database: UsageDatabase(url: URL(filePath: "/unused/usage"))))
        },
        CoreControls(testDescription: "routines", rowsThatNeedTheCore: 1) {
            AnyView(RoutinesSection(guide: $0, sample: routines, hasVoice: true))
        },
        CoreControls(testDescription: "panel at rest", rowsThatNeedTheCore: 3) { AnyView(PanelResting(guide: $0)) },
        CoreControls(testDescription: "panel with a warning", rowsThatNeedTheCore: 2) {
            AnyView(PanelWarning(guide: $0))
        },
        CoreControls(testDescription: "account", rowsThatNeedTheCore: 0) {
            AnyView(Planner(guide: $0, sample: AccountSample()))
        },
        CoreControls(testDescription: "profile", rowsThatNeedTheCore: 0) { AnyView(ProfilePage(guide: $0)) },
        CoreControls(testDescription: "notes", rowsThatNeedTheCore: 0) { AnyView(NotesPage(guide: $0)) },
        CoreControls(testDescription: "about", rowsThatNeedTheCore: 0) { AnyView(AboutPage(guide: $0)) },
    ]

    private static let routines = RoutineSample(
        routines: [SavedRoutine(name: "report", app: "Notes", site: "", stepCount: 2, lastUsedOn: nil)],
        now: .distantPast)
}

@Test(arguments: CoreControls.all)
@MainActor private func onlyTheControlsThatNeedTheCoreAreTurnedOffOnceItIsLost(_ controls: CoreControls) throws {
    let running = try Drawing(controls.view(try GuideSamples.running()))

    #expect(running.rowsThatDiffer(from: try Drawing(controls.view(try GuideSamples.running()))) == 0)
    #expect(running.rowsThatDiffer(from: try Drawing(controls.view(try GuideSamples.lost())))
        == controls.rowsThatNeedTheCore)
}

@Test @MainActor func whatTheMacKeepsStaysAvailableWhenTheCoreNeverStarts() throws {
    let starting = GuideSamples.starting()
    let missing = GuideSamples.starting()
    missing.failure = .missing

    let drawing = try Drawing(AnyView(GeneralPage(guide: starting)))

    #expect(drawing.rowsThatDiffer(from: try Drawing(AnyView(GeneralPage(guide: missing)))) == 0)
}

@Test(arguments: CoreState.allCases) @MainActor func theCoreIsNotLostWhileItAnswers(_ state: CoreState) throws {
    let guide = try GuideSamples.running()
    guide.status.apply(.state(state))

    #expect(!guide.isCoreLost)
}

@Test @MainActor func aCoreThatIsStillStartingIsNotLost() {
    #expect(!GuideSamples.starting().isCoreLost)
}

@Test(arguments: [
    #"{"v":1,"type":"bye"}"#,
    #"{"v":1,"type":"error","message":"no","fatal":true}"#,
]) @MainActor func aCoreThatSaysItEndedIsLost(_ line: String) throws {
    let guide = try GuideSamples.running()
    guide.status.apply(try #require(try CoreMessage.decode(line: Data(line.utf8))))

    #expect(guide.isCoreLost)
}

@Test(arguments: [Strings.Label.missing, .launchFailed]) @MainActor
func aCoreThatCouldNotStartIsLost(_ failure: Strings.Label) {
    let guide = GuideSamples.starting()
    guide.failure = failure

    #expect(guide.isCoreLost)
}
