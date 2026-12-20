import FreefallCore
import FreefallProtocol
@testable import FreefallUI
import Foundation
import Testing

@Test func guideStepsNumberDrawingsInArrivalOrderWithTheLatestCurrent() {
    let steps = guideSteps(["Open the menu", "", "Pick the item"])

    #expect(steps.map(\.number) == [1, 2, 3])
    #expect(steps.map(\.drawnLabel) == ["1. Open the menu", "2", "3. Pick the item"])
    #expect(steps.map(\.isCurrent) == [false, false, true])
}

@Test func guideStepsAreEmptyForNoDrawings() {
    #expect(guideSteps([]).isEmpty)
}

private func layerStatus(_ records: [String]) throws -> CoreStatus {
    var status = CoreStatus()
    for record in records {
        let line = Data("{\"v\":1,\(record)}".utf8)
        status.apply(try #require(try CoreMessage.decode(line: line)))
    }
    return status
}

@Test func theLayerKnowsWhenTheReplyIsGuiding() throws {
    let settings = #""type":"settings","settings":{"language":"en","activation":"hold","# +
        #""hold_key":"right_option","cloud":"auto","account":"key","mode":"guide"}"#
    let draw = #""type":"overlay","op":"draw","shape":"box","label":"a","frame":[0,0,30,40]"#

    let guiding = try layerStatus([settings, draw, draw, draw])
    #expect(LayerModel(guiding).isGuiding)
    #expect(LayerModel(guiding).marks.count == 3)

    let acting = try layerStatus([draw, draw])
    #expect(!LayerModel(acting).isGuiding)
}
