import AirflowProtocol
import SwiftUI

/// The key held while speaking, with the list that changes it.
struct HoldKeyRow: View {
    let guide: Guide
    let settings: AirflowProtocol.Settings
    @Environment(\.colorScheme) private var scheme
    @Environment(\.snapshot) private var snapshot

    var body: some View {
        GeneralRow(guide.strings.text(.key), hint: guide.strings.copy(.holdHint), last: true) {
            Group {
                if snapshot { face } else { menu }
            }
            .disabled(guide.isCoreLost)
            .accessibilityLabel(guide.strings.text(.key))
            .accessibilityValue(guide.strings.name(settings.holdKey))
        }
    }

    private var label: String {
        guide.strings.name(settings.holdKey) + " · " + guide.strings.copy(.change)
    }

    private var face: some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: SettingsDesign.buttonRadius)

        return Text(label).figtree(SettingsDesign.buttonSize, .medium).lineLimit(1)
            .padding(.horizontal, SettingsDesign.buttonInset + SettingsDesign.border)
            .frame(height: SettingsDesign.buttonHeight)
            .foregroundStyle(palette.ink)
            .background(palette.paper.opacity(SettingsDesign.controlFill), in: shape)
            .overlay(shape.strokeBorder(palette.shade.opacity(SettingsDesign.controlBorder)))
    }

    private var menu: some View {
        Menu {
            ForEach(HoldKey.allCases, id: \.self) { key in
                Button(guide.strings.name(key)) { choose(key) }
            }
        } label: {
            face
        }
        .menuStyle(.button).buttonStyle(.plain).menuIndicator(.hidden).fixedSize()
    }

    private func choose(_ key: HoldKey) {
        var changes = Changes(\.holdKey, key)
        changes.activation = .hold
        Task { await guide.select(changes) }
    }
}
