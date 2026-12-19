import SwiftUI

func makeToggleAnimation(reduceMotion: Bool) -> Animation? {
    reduceMotion ? nil : Design.toggleCurve
}

/// The capsule switch the design draws, with the label it needs for assistive use.
struct Flip: View {
    let on: Bool
    let label: String
    let action: () -> Void
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduced
    private var palette: Palette { Palette(scheme) }

    var body: some View {
        Button(action: action) {
            Capsule().fill(on ? palette.ink : palette.shade.opacity(Design.Alpha.off)).frame(
                width: Design.toggleSize.width, height: Design.toggleSize.height
            )
            .overlay(alignment: on ? .trailing : .leading) {
                Circle().fill(on && palette.dark ? palette.paper : .white).frame(
                    width: Design.thumbDiameter, height: Design.thumbDiameter
                )
                .shadow(color: Design.shade.opacity(Design.Alpha.thumb), radius: Design.thumbShadow.radius,
                        y: Design.thumbShadow.y)
                .padding(Design.Space.caption)
            }
        }
        .buttonStyle(.plain)
        .frame(width: Design.control, height: Design.control)
        .animation(makeToggleAnimation(reduceMotion: reduced), value: on)
        .accessibilityLabel(label)
        .accessibilityValue(on ? "1" : "0")
    }
}
