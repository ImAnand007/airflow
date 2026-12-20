import FreefallCore
import FreefallProtocol
@testable import FreefallUI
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

@Test func theBubbleSaysTheResultIsBeingCheckedWhileTheCoreWorks() throws {
    let status = try snapshot([
        #""type":"state","value":"acting","checking":true"#,
        #""type":"action","line":"press","status":"done","description":"Apretando «Enviar»""#,
    ])

    #expect(Message.live(status, strings: Strings(language: "es")) == .checking("Comprobando el resultado…"))
    #expect(Message.live(status, strings: Strings(language: "en")) == .checking("Checking the result…"))
}

@Test func theCheckingBubbleNeedsTheCoreToBeWorking() throws {
    let status = try snapshot([#""type":"state","value":"idle","checking":true"#])

    #expect(Message.live(status, strings: Strings(language: "en")) == nil)
}

@Test func aQuestionOutranksTheCheckingBubble() throws {
    let now = ContinuousClock.now
    let status = try snapshot([
        #""type":"state","value":"acting","checking":true"#,
        #""type":"confirm_request","id":"q","question":"¿Envío esto?","risk":"send","timeout_s":30"#,
    ], at: now)

    #expect(Message.live(status, strings: Strings(language: "es"), now: now) == .question("¿Envío esto?", ""))
}

@Test func anErrorOutranksTheCheckingBubble() throws {
    let now = ContinuousClock.now
    let status = try snapshot([
        #""type":"state","value":"acting","checking":true"#,
        #""type":"error","message":"boom","fatal":false"#,
    ], at: now)

    #expect(Message.live(status, strings: Strings(language: "en"), now: now) == .failure("boom"))
}

@Test func anAnswerOutranksTheCheckingBubble() throws {
    let now = ContinuousClock.now
    let status = try snapshot([
        #""type":"state","value":"acting","checking":true"#,
        #""type":"answer","text":"ok","lang":"en""#,
    ], at: now)

    #expect(Message.live(status, strings: Strings(language: "en"), now: now) == .answer("ok"))
}

@Test func thePrivatePageNoticeOutranksTheCheckingBubble() throws {
    let status = try snapshot([
        #""type":"state","value":"listening","private":true,"checking":true"#,
        #""type":"transcript","text":"entrá al banco","lang":"es","final":false"#,
    ])
    let strings = Strings(language: "es")

    #expect(Message.live(status, strings: strings) == .privacy(strings.copy(.privatePage)))
}
