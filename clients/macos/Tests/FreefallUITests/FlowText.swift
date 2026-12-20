import Testing
@testable import FreefallUI

@Test func aMeasuredLineGivesOneStartPerWord() {
    let face = FlowFace(size: 14, weight: .regular)
    let words = ["open", "the", "file"]
    let measured = face.measure(words[...])

    #expect(measured.starts.count == words.count)
    #expect(measured.starts.first == 0)
    #expect(measured.width > 0)
}

@Test func wordsAlongTheLineStartFurtherAway() {
    let face = FlowFace(size: 14, weight: .regular)
    let measured = face.measure(["one", "two", "three"][...])

    #expect(measured.starts == measured.starts.sorted())
    #expect(measured.starts[1] > 0 && measured.starts[2] > measured.starts[1])
}

@Test func aLineWithMoreWordsIsWider() {
    let face = FlowFace(size: 14, weight: .regular)
    let one = face.measure(["word"][...])
    let two = face.measure(["word", "word"][...])

    #expect(two.width > one.width)
    #expect(two.width > two.starts[1])
}

@Test func aBiggerFaceMeasuresTheSameWordsWider() {
    let small = FlowFace(size: 10, weight: .regular)
    let large = FlowFace(size: 20, weight: .regular)

    #expect(large.measure(["word"][...]).width > small.measure(["word"][...]).width)
}

@Test func theBaselineSitsInsideTheLineBox() {
    let face = FlowFace(size: 14, weight: .regular)
    let baseline = face.baseline(in: 20)

    #expect(baseline > 0 && baseline < 20)
}
