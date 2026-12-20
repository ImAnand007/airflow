import FreefallCore
import FreefallProtocol
@testable import FreefallUI
import CoreGraphics
import Foundation
import Testing

private func snapshot(_ records: [String], at now: ContinuousClock.Instant = .now) throws -> CoreStatus {
    var status = CoreStatus()
    for record in records {
        let line = Data("{\"v\":1,\(record)}".utf8)
        status.apply(try #require(try CoreMessage.decode(line: line)), at: now)
    }
    return status
}

@Test func notesAndDrawingsExpireIndependently() throws {
    let now = ContinuousClock.now
    let drawing = #""type":"overlay","op":"draw","shape":"box","label":"a","frame":[0,0,30,40]"#
    let note = #""type":"overlay","op":"note","text":"b""#
    var status = try snapshot([drawing, note, drawing + #", "ms":200"#, note + #", "ms":100"#], at: now)

    #expect(LayerModel(status, at: now).nextRefresh == now + .milliseconds(100))
    let later = LayerModel(status, at: now + .milliseconds(100))
    #expect(later.notes.count == 1 && later.marks.count == 2)
    #expect(later.nextRefresh == now + .milliseconds(200))
    #expect(LayerModel(status, at: now + .seconds(1)).nextRefresh == now + .seconds(5))
    #expect(LayerModel(status, at: now + .seconds(5)).nextRefresh == now + .seconds(6))
    #expect(LayerModel(status, at: now + .seconds(6)).nextRefresh == nil)

    status.apply(.overlay(.clear), at: now)
    #expect(LayerModel(status, at: now).nextRefresh == nil)
}

@Test func burstsEvictOldestWithinEachKind() throws {
    let now = ContinuousClock.now
    let records = (0...24).flatMap { index in [
        #""type":"overlay","op":"draw","shape":"text","label":"\#(index)","frame":[0,0,30,40]"#,
        #""type":"overlay","op":"note","text":"\#(index)""#,
    ] }
    let layer = LayerModel(try snapshot(records, at: now), at: now)
    let labels = layer.marks.compactMap { mark -> String? in
        guard case .draw(let drawing) = mark.content else { return nil }
        return drawing.label
    }
    #expect(labels == (1...24).map(String.init))
    #expect(layer.notes.map(\.content.text) == ["21", "22", "23", "24"])
}

@Test(arguments: CoreState.allCases) func menuReflectsActivity(_ state: CoreState) throws {
    let settings = #""type":"settings","settings":{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"key"}"#
    var status = try snapshot([settings])
    status.apply(.state(state))
    let english = MenuModel(status, strings: Strings(language: "en"))
    let spanish = MenuModel(status, strings: Strings(language: "es-AR"))

    #expect(!english.symbol.isEmpty)
    #expect(english.line != spanish.line)
    #expect(english.toggle == (state == .stopped ? "Start" : "Stop"))
    #expect(spanish.toggle == (state == .stopped ? "Empezar" : "Frenar"))
    #expect(spanish.groups.allSatisfy { $0.choices.filter(\.checked).count == 1 })
    if state == .idle { #expect(spanish.line == "Mantené ⌥ derecha y hablá") }
}

@Test func deniedAndUnknownPermissionsLinkToDistinctPanes() throws {
    let record = #""type":"permissions","accessibility":"granted","microphone":"denied","screen_recording":"unknown","automation":"granted""#
    let menu = MenuModel(try snapshot([record]), strings: Strings(language: "en"))
    #expect(menu.missing.map(\.title) == ["Microphone", "Screen Recording"])
    #expect(menu.missing.map(\.url.absoluteString) == [
        "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone",
        "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture",
    ])
    #expect(menu.missing.map(\.permission) == [.microphone, nil])
}

@Test(arguments: [
    (true, true, true),
    (true, true, false),
    (true, false, true),
    (true, false, false),
    (false, true, true),
    (false, true, false),
    (false, false, true),
    (false, false, false),
])
func thePanelListsOnlyThePermissionsTheGuideCanAskFor(
    _ microphone: Bool, _ accessibility: Bool, _ inputMonitoring: Bool) throws {
    let access = { (granted: Bool) in granted ? "granted" : "denied" }
    let record = #""type":"permissions","accessibility":"\#(access(accessibility))","microphone":"\#(access(microphone))","screen_recording":"denied","automation":"\#(access(inputMonitoring))""#
    let requests = MenuModel(try snapshot([record]), strings: Strings(language: "en")).requests
    var expected: [PermissionKind] = []
    if !accessibility { expected.append(.accessibility) }
    if !microphone { expected.append(.microphone) }
    if !inputMonitoring { expected.append(.inputMonitoring) }

    #expect(requests.map(\.kind) == expected)
    #expect(requests.allSatisfy { !$0.granted })
}

@Test func deniedInputMonitoringLinksToItsPrivacyPaneInBothLanguages() throws {
    let record = #""type":"permissions","accessibility":"granted","microphone":"granted","screen_recording":"granted","automation":"denied""#
    let english = MenuModel(try snapshot([record]), strings: Strings(language: "en"))
    let spanish = MenuModel(try snapshot([record]), strings: Strings(language: "es-AR"))
    let url = "x-apple.systempreferences:com.apple.preference.security?Privacy_ListenEvent"

    #expect(english.missing.map(\.title) == ["Input Monitoring"])
    #expect(spanish.missing.map(\.title) == ["Monitorización de entrada"])
    #expect(english.missing.map(\.url.absoluteString) == [url])
    #expect(spanish.missing.map(\.url.absoluteString) == [url])
    #expect(english.missing.map(\.permission) == [.inputMonitoring])
}

@Test func grantedInputMonitoringIsNeitherMissingNorRequested() throws {
    let record = #""type":"permissions","accessibility":"granted","microphone":"granted","screen_recording":"granted","automation":"granted""#
    let menu = MenuModel(try snapshot([record]), strings: Strings(language: "en"))

    #expect(menu.missing.isEmpty)
    #expect(menu.requests.isEmpty)
}

@Test func aMissingInputMonitoringRowDoesNotRequireTheSettingsPane() throws {
    let record = #""type":"permissions","accessibility":"granted","microphone":"granted","screen_recording":"granted","automation":"denied""#
    let requests = MenuModel(try snapshot([record]), strings: Strings(language: "en")).requests

    #expect(requests == [Permission(kind: .inputMonitoring, granted: false, needsSettings: false)])
}

@Test func aRefusedMicrophoneOnlyOffersSystemSettings() throws {
    let strings = Strings(language: "en")
    let refused = #""type":"permissions","accessibility":"granted","microphone":"denied","screen_recording":"granted","automation":"granted""#
    let notAsked = #""type":"permissions","accessibility":"granted","microphone":"unknown","screen_recording":"granted","automation":"granted""#

    let refusedRequests = MenuModel(try snapshot([refused]), strings: strings).requests
    let notAskedRequests = MenuModel(try snapshot([notAsked]), strings: strings).requests

    #expect(refusedRequests == [Permission(kind: .microphone, granted: false, needsSettings: true)])
    #expect(notAskedRequests == [Permission(kind: .microphone, granted: false, needsSettings: false)])
}

@Test func primaryTopEdgeIsSharedByOffsetDisplays() throws {
    let primary = CGRect(x: 0, y: 0, width: 1440, height: 900)
    let left = CGRect(x: -1280, y: -100, width: 1280, height: 1024)
    let decoder = JSONDecoder()
    let mainFrame = try decoder.decode(Frame.self, from: Data("[20,30,40,50]".utf8))
    let leftFrame = try decoder.decode(Frame.self, from: Data("[-1200,920,40,50]".utf8))
    #expect(placement(mainFrame, screens: [primary]) == CGRect(x: 20, y: 820, width: 40, height: 50))
    #expect(placement(leftFrame, screens: [primary, left]) == CGRect(x: -1200, y: -70, width: 40, height: 50))
    #expect(placement(leftFrame, screens: [primary]) == nil)
}

@Test func layerDeadlinesDoNotRestartOnRefresh() throws {
    let now = ContinuousClock.now
    let status = try snapshot([
        #""type":"answer","text":"ok","lang":"en""#,
        #""type":"overlay","op":"draw","shape":"circle","label":"a","frame":[0,0,30,40]"#,
        #""type":"overlay","op":"ring","label":"b","frame":[0,0,30,40],"ms":250"#,
        #""type":"confirm_request","id":"x","question":"Send?","risk":"send","timeout_s":3"#,
    ], at: now)
    #expect(LayerModel(status, at: now).marks.count == 2)
    let later = LayerModel(status, at: now + .milliseconds(300))
    #expect(later.marks.count == 1)
    #expect(later.remaining == 3)
    #expect(later.answer?.content.text == "ok")
    let expired = LayerModel(status, at: now + .seconds(7))
    #expect(expired.question == nil && expired.answer == nil && expired.marks.isEmpty)
}

@Test func anAnswerStaysUpLongEnoughToReadAndGoesWhenDismissed() throws {
    let now = ContinuousClock.now
    let short = try snapshot([#""type":"answer","text":"ok","lang":"en""#], at: now)
    let long = try snapshot([#""type":"answer","text":"\#(String(repeating: "a", count: 1400))","lang":"en""#], at: now)
    let shortUntil = try #require(short.answer?.until)
    let longUntil = try #require(long.answer?.until)

    #expect(shortUntil >= now + .seconds(6))
    #expect(longUntil >= now + .seconds(100))

    var dismissed = short
    let cleared = dismissed.dismissAnswer(id: short.answerID)

    #expect(cleared)
    #expect(Message.live(dismissed, strings: Strings(language: "en"), now: now) == nil)
}

@Test func aLateDismissalCannotClearAnIdenticalNewAnswer() throws {
    let now = ContinuousClock.now
    var status = try snapshot([#""type":"answer","text":"ok","lang":"en""#], at: now)
    let displayed = status.answerID
    let answer = try #require(status.answer)

    status.apply(.answer(answer.content), at: now)
    let cleared = status.dismissAnswer(id: displayed)

    #expect(!cleared)
    #expect(status.answer == answer)
}

@Test func aTallAnswerFitsAboveTheDockOnAnOffsetScreen() {
    let visible = CGRect(x: 0, y: -540, width: 960, height: 500)
    let layout = AnswerLayout(visible: visible, bottom: -520)

    #expect(layout.bottom >= visible.minY)
    #expect(layout.textHeight > 0)
    #expect(layout.bottom + layout.textHeight + 2 * Design.Space.group + AnswerLayout.inset <= visible.maxY)
}

@Test func aPrivatePageSaysSoInsteadOfTheWords() throws {
    let status = try snapshot([
        #""type":"state","value":"listening","private":true"#,
        #""type":"transcript","text":"entrá al banco","lang":"es","final":false"#,
    ])
    let strings = Strings(language: "es")
    guard let message = Message.live(status, strings: strings) else {
        Issue.record("no bubble")
        return
    }
    #expect(message == .privacy(strings.copy(.privatePage)))
}

@Test func theBubbleFollowsWorkInAnotherWindowAndItsPlaceInThePlan() throws {
    let status = try snapshot([
        #""type":"state","value":"acting","background":{"app":"Google Chrome"}"#,
        #""type":"action","line":"press","status":"done","description":"Apretando «Abrir»","app":"Google Chrome","step":2,"of":3"#,
    ])
    let strings = Strings(language: "es")
    guard let message = Message.live(status, strings: strings) else {
        Issue.record("no bubble")
        return
    }
    #expect(message == .background(strings.copy(.continuesIn("Google Chrome")), strings.copy(.stepOf(2, 3))))
}

@Test func anActingBubbleShowsTheDescriptionAndTheStep() throws {
    let status = try snapshot([
        #""type":"state","value":"acting""#,
        #""type":"action","line":"press","status":"done","description":"Apretando «Enviar»","app":"Mail","step":2,"of":3"#,
    ])
    let strings = Strings(language: "es")

    #expect(Message.live(status, strings: strings) == .acting("Apretando «Enviar»", "2 de 3"))
}

@Test func aStepShowsItsPlaceInThePlanAndItsRepetitionCount() throws {
    let status = try snapshot([
        #""type":"state","value":"acting""#,
        #""type":"action","line":"press","status":"done","description":"Apretando «Siguiente»","app":"Preview","step":2,"of":3,"count":5"#,
    ])
    let strings = Strings(language: "es")

    #expect(Message.live(status, strings: strings) == .acting("Apretando «Siguiente»", "2 de 3 · ×5"))
}

@Test func repetitionProgressSurvivesTheReturnToIdle() throws {
    let now = ContinuousClock.now
    let status = try snapshot([
        #""type":"state","value":"acting""#,
        #""type":"action","line":"press","status":"done","step":2,"of":3,"count":5"#,
        #""type":"state","value":"idle""#,
    ], at: now)
    let strings = Strings(language: "en")

    #expect(Message.live(status, strings: strings, now: now) == .done("2 of 3 · ×5"))
}

@Test func aQuestionCarriesWhatItIsAbout() throws {
    let record = #""type":"confirm_request","id":"q","question":"¿Envío esto?","risk":"send","timeout_s":30,"detail":"Botón «Enviar» en Mail""#
    let status = try snapshot([record])
    let question = try #require(LayerModel(status).question)

    #expect(question.detail == "Botón «Enviar» en Mail")
}

@Test @MainActor func theBubbleSaysWhatWasLookedAtUntilTheCommandEnds() throws {
    var status = try snapshot([
        #""type":"state","value":"listening""#,
        #""type":"looked","app":"Figma","surface":true"#,
        #""type":"state","value":"thinking""#,
    ])
    let strings = Strings(language: "es")
    @MainActor func line() -> String? {
        guard let message = Message.live(status, strings: strings) else { return nil }
        var bubble = Bubble(message, strings: strings) { _ in }
        bubble.looked = status.looked
        return bubble.lookedLine
    }

    #expect(line() == "Miró Figma")
    status.apply(.state(.acting))
    #expect(line() == "Miró Figma")
    status.apply(.state(.idle))
    #expect(status.looked == nil && line() == nil)
}

@Test @MainActor func aLookedLineIsShownOnlyWhileTheBubbleThinksOrActs() throws {
    let strings = Strings(language: "en")
    let picture = Looked(app: "Preview", surface: false)
    var thinking = Bubble(.thinking("Thinking…"), strings: strings) { _ in }
    var answering = Bubble(.answer("It is 6,961 metres high."), strings: strings) { _ in }
    thinking.looked = picture
    answering.looked = picture

    #expect(thinking.lookedLine == "Looked at Preview")
    #expect(answering.lookedLine == nil)
}

@Test func staleActionsExplainWhyTheActionStopped() throws {
    let now = ContinuousClock.now
    let status = try snapshot([
        #""type":"state","value":"acting""#,
        #""type":"action","line":"key","status":"stale""#,
        #""type":"state","value":"idle""#,
    ], at: now)
    for language in ["es", "en"] {
        guard case .failure(let message) = Message.live(status, strings: Strings(language: language), now: now) else {
            Issue.record("Expected an explanation for the skipped action")
            return
        }
        #expect(!message.contains("stale"))
        #expect(message.count > 20)
    }
}
