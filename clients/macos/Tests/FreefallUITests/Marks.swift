import AppKit
import CoreGraphics
import FreefallProtocol
@testable import FreefallUI
import Testing

private let canvas = CGRect(x: 0, y: 0, width: 1280, height: 800)
/// The control of the on screen design's pointing state, in global coordinates.
private let control = CGRect(x: 938, y: 694, width: 88, height: 36)
/// The design draws the arrow from the control's near corner and the label from the arrow's tail.
private let tipOutset: CGFloat = 10
private let tipDrop: CGFloat = 18
private let labelGap: CGFloat = 13.5
private let labelRise: CGFloat = 2
private let arrowReach: CGFloat = Design.arrowTip.x - Design.arrowTail.x
private let arrowSpace: CGFloat = Design.arrowTail.y - Design.arrowTip.y

private func mark(_ shape: MarkShape, label: String = "", isCurrent: Bool = true) -> Annotation {
    Annotation(visible: canvas, target: control, shape: shape, label: label,
               isGuideStep: true, isCurrent: isCurrent, until: .now)
}

@MainActor @Test func theRingOutlinesTheControlAtTheDesignsMargin() throws {
    let layer = mark(.box).makeLayer(scale: 2, row: 0)
    let path = try #require(layer.path)

    #expect(path.boundingBoxOfPath == control.insetBy(dx: -5.25, dy: -5.25))
    #expect(layer.lineWidth == Design.ringWidth)
    #expect(layer.strokeColor == Design.ringColor.cgColor)
}

@MainActor @Test func theHaloSpreadsFivePointsOutsideTheRing() throws {
    let layer = mark(.box).makeLayer(scale: 2, row: 0)
    let halo = try #require(layer.sublayers?.first as? CAShapeLayer)
    let path = try #require(halo.path)

    #expect(halo.lineWidth == Design.halo)
    #expect(path.boundingBoxOfPath == control.insetBy(dx: -8.5, dy: -8.5))
    #expect(path.boundingBoxOfPath.insetBy(dx: -Design.halo / 2, dy: -Design.halo / 2)
        == control.insetBy(dx: -11, dy: -11))
}

@MainActor @Test func theArrowTipSitsOutsideTheControlAndTheLabelBelowIt() throws {
    let layer = mark(.arrow, label: "Acá: Exportar").makeLayer(scale: 2, row: 0)
    let shaft = try #require(layer.path?.boundingBoxOfPath)
    let label = try #require(layer.sublayers?.first)
    let tail = CGPoint(x: control.minX - tipOutset - arrowReach, y: control.minY - tipDrop - arrowSpace)

    #expect(shaft.maxX == control.minX - tipOutset && shaft.maxY == control.minY - tipDrop)
    #expect(shaft.width == arrowReach && shaft.height == arrowSpace)
    #expect(label.frame.maxX == tail.x + labelGap && label.frame.maxY == tail.y + labelRise)
}

@MainActor @Test func theLabelDrawsItsWordsInWhiteOnTheInkFace() throws {
    let layer = mark(.arrow, label: "Acá: Exportar").makeLayer(scale: 2, row: 0)
    let label = try #require(layer.sublayers?.first)
    let text = try #require(label.sublayers?.first as? CATextLayer)

    #expect(label.cornerRadius == Design.labelRadius)
    #expect(label.backgroundColor == Design.labelColor.cgColor)
    #expect(text.string as? String == "Acá: Exportar")
    #expect(text.foregroundColor == NSColor.white.cgColor)
    #expect(text.fontSize == Design.labelSize)
}

@MainActor @Test func aMarkWithoutWordsDrawsNoLabel() {
    #expect((mark(.text, label: "").makeLayer(scale: 2, row: 0).sublayers?.count ?? 0) == 0)
    #expect((mark(.text, label: "Acá").makeLayer(scale: 2, row: 0).sublayers?.count ?? 0) == 1)
}

@MainActor @Test func aStepThatIsNotCurrentDrawsFainter() throws {
    let current = try #require(mark(.box, isCurrent: true).makeLayer(scale: 2, row: 0).strokeColor)
    let past = try #require(mark(.box, isCurrent: false).makeLayer(scale: 2, row: 0).strokeColor)

    #expect(current != past)
    #expect(current.alpha > past.alpha)
}

@Test func theLabelPaysForItsPaddingOnEverySide() {
    let short = MarkLabel("Acá")
    let long = MarkLabel("Acá: Exportar")

    #expect(MarkLabel("").size == .zero)
    #expect(long.size.width > short.size.width)
    #expect(long.size.height == short.size.height)
}
