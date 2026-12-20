import SwiftUI

/// Measurements of the menu bar panel, as the design draws them.
enum PanelDesign {
    static let width: CGFloat = 340
    static let radius: CGFloat = 20
    static let gap: CGFloat = 10
    /// A CSS border takes room inside its box; an overlay stroke does not, so each padding adds it.
    static let border: CGFloat = 1
    static let padding = EdgeInsets(top: 17, leading: 19, bottom: 13, trailing: 19)

    static let headerGap: CGFloat = 10
    static let logo: CGFloat = 28
    static let titleSize: CGFloat = 15
    static let titleTracking = -0.01
    static let subtitleSize: CGFloat = 12.5
    static let subtitleTop: CGFloat = 1

    static let toggleHit = CGSize(width: 44, height: 30)
    static let toggleTrack = CGSize(width: 38, height: 22)
    static let toggleThumb: CGFloat = 18
    static let toggleThumbInset: CGFloat = 2
    static let toggleOff = 0.18
    static let toggleThumbAlpha = 0.30
    static let toggleThumbShadow: CGFloat = 1.5
    static let toggleThumbY: CGFloat = 1

    static let segmentPad: CGFloat = 3
    static let segmentRadius: CGFloat = 11
    static let segmentHeight: CGFloat = 32
    static let segmentItemRadius: CGFloat = 8
    static let segmentSize: CGFloat = 13
    static let segmentFill = 0.07

    static let cardRadius: CGFloat = 13
    static let cardPadding = EdgeInsets(top: 11, leading: 13, bottom: 11, trailing: 13)
    static let cardGap: CGFloat = 7
    static let cardFill = 0.045

    static let labelSize: CGFloat = 12.5
    static let labelLineHeight = 1.4
    static let quoteSize: CGFloat = 14
    static let quoteLineHeight = 1.35

    /// The line box Figtree's own metrics give in the text system: 0.95 em of ascent and 0.25 em of
    /// descent, each rounded to a whole point, which is a little shorter than the design's own box.
    static let ascentRatio: CGFloat = 0.95
    static let descentRatio: CGFloat = 0.25

    static func lineBox(_ size: CGFloat) -> CGFloat {
        (size * ascentRatio).rounded() + (size * descentRatio).rounded()
    }

    static let rowGap: CGFloat = 12
    static let rowHeight: CGFloat = 32
    static let rowSize: CGFloat = 13.5
    static let rowValueSize: CGFloat = 13
    static let rowValueGap: CGFloat = 4
    static let chevron: CGFloat = 13
    static let chevronWeight: CGFloat = 1.7

    static let stepGap: CGFloat = 8
    static let stepSize: CGFloat = 13
    /// The design rounds a 13 pt line box up to a whole point, so a step row is 16 tall.
    static let stepRowHeight: CGFloat = 16
    static let stepMarker: CGFloat = 15
    static let stepNumber: CGFloat = 10.5
    static let stepCheckWeight: CGFloat = 1.9
    static let stepTrack = 0.10

    static let actionGap: CGFloat = 10
    static let buttonGap: CGFloat = 8
    static let buttonInset: CGFloat = 14
    static let buttonRadius: CGFloat = 11
    static let buttonSize: CGFloat = 13.5
    static let smallButton: CGFloat = 30
    static let rowButton: CGFloat = 32
    static let guideButton: CGFloat = 34
    static let primaryButton: CGFloat = 36

    static let eyeSize: CGFloat = 15
    static let eyeWeight: CGFloat = 1.7

    static let footerTop: CGFloat = 2
    static let footerSize: CGFloat = 13
    static let footerHeight: CGFloat = 30
    static let footerInset: CGFloat = 2
    static let divider = 0.07

    static let barHeight: CGFloat = 6
    static let barRadius: CGFloat = 3
    static let barTrack = 0.10

    static let warningFill = 0.16
    static let warningGap: CGFloat = 8
    static let warningSize: CGFloat = 13
    static let warningLineHeight = 1.4
    static let warningIcon: CGFloat = 16
    static let warningIconWeight: CGFloat = 1.7
    static let caution = Design.color(0x7A4A00)
    static let amber = Design.color(0xE8A02A)

    static let waveGap: CGFloat = 4
    static let waveWidth: CGFloat = 4
    static let waveRadius: CGFloat = 2
    static let waveHeight: CGFloat = 28
    static let waveBars: [(height: CGFloat, opacity: Double)] = [
        (8, 0.5), (16, 0.7), (24, 1), (13, 0.8), (20, 0.9),
        (9, 0.6), (17, 0.8), (26, 1), (12, 0.7), (6, 0.5),
    ]
}
