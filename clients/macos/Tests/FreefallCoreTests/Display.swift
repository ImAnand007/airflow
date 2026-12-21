import Foundation
import FreefallCore
import Testing

@Test(.timeLimit(.minutes(1))) func slowDisplayShowsLatestTranscriptWithoutReplayingMeterTicks() async {
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    var display = await session.displayUpdates().makeAsyncIterator()
    var records = await session.updates().makeAsyncIterator()
    _ = await display.next()
    _ = await records.next()
    await session.connect()

    pipe.receive(Data(#"{"v":1,"type":"state","value":"listening"}"#.utf8))
    pipe.receive(Data(#"{"v":1,"type":"transcript","text":"open","lang":"en","final":false}"#.utf8))
    for _ in 0..<50 {
        pipe.receive(Data(#"{"v":1,"type":"level","value":0.42}"#.utf8))
    }
    pipe.receive(Data(#"{"v":1,"type":"transcript","text":"open notes","lang":"en","final":false}"#.utf8))
    for _ in 0..<53 { _ = await records.next() }
    let latest = await session.status

    let frame = await display.next()
    #expect(frame == latest)
    #expect(frame?.state == .listening)
    #expect(frame?.level == 0.42)
    #expect(frame?.transcript?.text == "open notes")
    pipe.receive(Data(#"{"v":1,"type":"state","value":"stopped"}"#.utf8))
    #expect(await display.next()?.state == .stopped)
    await pipe.close()
}
