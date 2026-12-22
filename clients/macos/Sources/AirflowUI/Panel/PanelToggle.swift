import SwiftUI

/// The on and off switch of the panel, with the label assistive use needs.
struct PanelToggle: View {
    let on: Bool
    let label: String
    let action: () -> Void
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduced
    private var palette: Palette { Palette(scheme) }

    var body: some View {
        Button(action: action) {
            Capsule().fill(on ? palette.ink : palette.shade.opacity(PanelDesign.toggleOff))
                .frame(width: PanelDesign.toggleTrack.width, height: PanelDesign.toggleTrack.height)
                .overlay(alignment: on ? .trailing : .leading) {
                    Circle().fill(on && palette.dark ? palette.paper : .white)
                        .frame(width: PanelDesign.toggleThumb, height: PanelDesign.toggleThumb)
                        .shadow(color: Design.shade.opacity(PanelDesign.toggleThumbAlpha),
                                radius: PanelDesign.toggleThumbShadow, y: PanelDesign.toggleThumbY)
                        .padding(PanelDesign.toggleThumbInset)
                }
        }
        .buttonStyle(.plain)
        .frame(width: PanelDesign.toggleHit.width, height: PanelDesign.toggleHit.height, alignment: .trailing)
        .animation(makeToggleAnimation(reduceMotion: reduced), value: on)
        .accessibilityLabel(label)
        .accessibilityValue(on ? "1" : "0")
    }
}
