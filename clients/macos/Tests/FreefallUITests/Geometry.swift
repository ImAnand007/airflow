import FreefallProtocol
import FreefallUI
import CoreGraphics
import Testing

private let screen = CGRect(x: -1000, y: 40, width: 960, height: 700)
private let target = CGRect(x: -860, y: 210, width: 80, height: 32)
private let bubble = CGSize(width: 130, height: 30)

@Test func toolbarArrowsBendDownToTheirLabel() throws {
    let toolbar = CGRect(x: -240, y: 620, width: 90, height: 36)
    let arrow = MarkLayout(visible: screen).mark(.arrow, around: toolbar, bubble: bubble)
    let bounds = try #require(arrow.path?.boundingBoxOfPath)
    #expect(bounds.maxX == toolbar.minX - 10 && bounds.maxY == toolbar.minY - 18)
    #expect(bounds.width == 126 && bounds.height == 86)
    #expect(arrow.bubble?.maxY == bounds.minY + 2)
}

@Test func outlinesSurroundTheTargetAndEmphasisTracksItsEdges() throws {
    let layout = MarkLayout(visible: screen)
    let circle = try #require(layout.mark(.circle, around: target).path?.boundingBoxOfPath)
    #expect(circle.width == circle.height)
    #expect(circle.width > hypot(target.width, target.height))
    #expect(circle.midX == target.midX && circle.midY == target.midY)
    let box = try #require(layout.mark(.box, around: target).path?.boundingBoxOfPath)
    #expect(box.contains(target) && box.width < circle.width)
    let line = try #require(layout.mark(.underline, around: target).path?.boundingBoxOfPath)
    #expect(line.maxY < target.minY && line.width == target.width)
    #expect(layout.mark(.highlight, around: target).path?.boundingBoxOfPath == target)
}

@Test func arrowsPointToTheNearEdgeFromTheRoomierSide() throws {
    let layout = MarkLayout(visible: screen)
    let right = layout.mark(.arrow, around: target, bubble: bubble)
    let shaft = try #require(right.path?.boundingBoxOfPath)
    #expect(shaft.minX == target.maxX && shaft.midY == target.midY)
    #expect(try #require(right.bubble).minX > shaft.maxX)

    let other = target.offsetBy(dx: 600, dy: 0)
    let left = layout.mark(.arrow, around: other, bubble: bubble)
    let reversed = try #require(left.path?.boundingBoxOfPath)
    #expect(reversed.maxX == other.minX && reversed.midY == other.midY)
    #expect(try #require(left.bubble).maxX < reversed.minX)
}

@Test func textAndNotesUseFreeSpaceAndStackAboveCaptions() throws {
    let layout = MarkLayout(visible: screen)
    let label = layout.mark(.text, around: target, bubble: bubble)
    #expect(label.path == nil)
    #expect(try #require(label.bubble).minX > target.maxX)
    #expect(layout.note(bubble, beside: target) == label.bubble)
    let other = target.offsetBy(dx: 600, dy: 0)
    #expect(layout.note(bubble, beside: other).maxX < other.minX)
    let first = layout.note(bubble)
    #expect(first.midX == screen.midX && first.minY > layout.captions.maxY)
    #expect(layout.note(bubble, row: 1).minY > first.maxY)
}

@Test func wideTargetsLeaveRoomAboveForThePointerAndNote() throws {
    let layout = MarkLayout(visible: screen)
    let wide = CGRect(x: screen.minX, y: 120, width: screen.width, height: 30)
    let arrow = layout.mark(.arrow, around: wide, bubble: bubble)
    let shaft = try #require(arrow.path?.boundingBoxOfPath)
    #expect(shaft.minY == wide.maxY && shaft.midX == wide.midX)
    #expect(try #require(arrow.bubble).minY > shaft.maxY)
    #expect(layout.note(bubble, beside: wide).minY > wide.maxY)
}

@Test func aFlushTargetKeepsItsInnerEdge() throws {
    let layout = MarkLayout(visible: screen)
    let flush = CGRect(x: screen.minX, y: screen.midY, width: 80, height: 32)
    let arrow = layout.mark(.arrow, around: flush, bubble: bubble)
    #expect(try #require(arrow.path).boundingBoxOfPath.minX == flush.maxX)
}

@Test(arguments: [MarkShape.circle, .box, .underline, .highlight, .arrow, .text])
func marksStayInTheVisibleArea(_ shape: MarkShape) throws {
    let layout = MarkLayout(visible: screen)
    for corner in [CGPoint(x: screen.minX, y: screen.minY), CGPoint(x: screen.maxX - 20, y: screen.maxY - 20)] {
        let frame = CGRect(origin: corner, size: CGSize(width: 20, height: 20))
        let mark = layout.mark(shape, around: frame, bubble: CGSize(width: 1500, height: 30))
        #expect(screen.contains(try #require(mark.bubble)))
        if let path = mark.path {
            #expect(screen.contains(path.boundingBoxOfPath.insetBy(dx: -1.5, dy: -1.5)))
        }
    }
}
