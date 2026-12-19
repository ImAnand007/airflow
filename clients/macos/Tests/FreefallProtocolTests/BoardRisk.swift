import Foundation
import FreefallProtocol
import Testing

@Test func boardRiskDecodesAndRoundTripsThroughTheWire() throws {
    let line = #"{"v":1,"type":"confirm_request","id":"c-1","question":"Confirm the action on square e4?","risk":"board","timeout_s":30,"detail":"e4"}"#
    let event = try #require(try CoreMessage.decode(line: Data(line.utf8)))
    guard case .confirmRequest(let confirmation) = event else {
        Issue.record("expected a confirmation request")
        return
    }

    #expect(confirmation.id == "c-1")
    #expect(confirmation.question == "Confirm the action on square e4?")
    #expect(confirmation.risk == .board)
    #expect(confirmation.timeoutSeconds == 30)
    #expect(confirmation.detail == "e4")

    let encoded = try encode(event)
    #expect(try CoreMessage.decode(line: encoded) == event)
    #expect(try JSONSerialization.jsonObject(with: encoded) as? NSDictionary
        == JSONSerialization.jsonObject(with: Data(line.utf8)) as? NSDictionary)
}
