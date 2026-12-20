import CoreGraphics
import Testing
@testable import FreefallUI

private func box(_ data: String) -> CGRect {
    VectorPath.parse(data).cgPath.boundingBoxOfPath
}

private func isClose(_ rect: CGRect, _ expected: CGRect, tolerance: CGFloat = 0.01) -> Bool {
    abs(rect.minX - expected.minX) < tolerance && abs(rect.minY - expected.minY) < tolerance
        && abs(rect.width - expected.width) < tolerance && abs(rect.height - expected.height) < tolerance
}

@Test func movingAndDrawingLinesMakesABox() {
    let path = box("M 0 0 L 10 0 L 10 5 L 0 5 Z")

    #expect(isClose(path, CGRect(x: 0, y: 0, width: 10, height: 5)))
}

@Test func relativeCommandsFollowThePen() {
    let path = box("M 4 4 l 10 0 l 0 6 l -10 0 z")

    #expect(isClose(path, CGRect(x: 4, y: 4, width: 10, height: 6)))
}

@Test func horizontalAndVerticalCommandsBendThePen() {
    let path = box("M 0 0 H 10 V 8 H 0 Z")

    #expect(isClose(path, CGRect(x: 0, y: 0, width: 10, height: 8)))
}

@Test func aCommandWithoutItsLetterRepeatsTheLastOne() {
    let absolute = box("M 0 0 10 0 10 10 0 10")
    let relative = box("m 0 0 10 0 0 10 -10 0")

    #expect(isClose(absolute, CGRect(x: 0, y: 0, width: 10, height: 10)))
    #expect(isClose(relative, CGRect(x: 0, y: 0, width: 10, height: 10)))
}

@Test func commasAndSpacesSeparateNumbers() {
    let path = box("M0,0L10,0L10,5Z")

    #expect(isClose(path, CGRect(x: 0, y: 0, width: 10, height: 5)))
}

@Test func negativeNumbersKeepTheirSign() {
    let path = box("M 0 0 L -5 0 L -5 -5 Z")

    #expect(isClose(path, CGRect(x: -5, y: -5, width: 5, height: 5)))
}

@Test func aCubicStaysInsideItsControlHull() {
    let path = box("M 0 0 C 0 10 10 10 10 0")

    #expect(isClose(path, CGRect(x: 0, y: 0, width: 10, height: 7.5)))
}

@Test func aSmoothCubicMirrorsThePreviousControl() {
    let smooth = box("M 0 0 C 0 10 10 10 10 0 S 20 -10 20 0")
    let explicit = box("M 0 0 C 0 10 10 10 10 0 C 10 -10 20 -10 20 0")

    #expect(smooth == explicit)
    #expect(isClose(smooth, CGRect(x: 0, y: -7.5, width: 20, height: 15)))
}

@Test func anArcBulgesFromItsChord() {
    let path = box("M 0 0 A 10 10 0 0 1 20 0")

    #expect(isClose(path, CGRect(x: path.minX, y: path.minY, width: 20, height: 10)))
}

@Test func aRelativeArcEndsRelativeToThePen() {
    let absolute = box("M 0 0 A 10 10 0 0 1 20 0")
    let relative = box("M 0 0 a 10 10 0 0 1 20 0")

    #expect(relative == absolute)
}

@Test func closingReturnsToTheStartOfTheSubpath() {
    let path = box("M 2 2 L 12 2 L 12 12 Z")
    let closed = VectorPath.parse("M 2 2 L 12 2 L 12 12 Z")

    #expect(isClose(path, CGRect(x: 2, y: 2, width: 10, height: 10)))
    #expect(closed.cgPath.boundingBoxOfPath.contains(CGPoint(x: 2, y: 2)))
}
