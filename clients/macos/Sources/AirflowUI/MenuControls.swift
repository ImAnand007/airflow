import AirflowProtocol
import SwiftUI

/// The Actuar and Guiar control of the panel, drawn as the design shows it.
struct PanelModeControl: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    private var strings: Strings { guide.strings }

    var body: some View {
        HStack(spacing: 0) {
            segment(.act, strings.copy(.modeAct))
            segment(.guide, strings.copy(.modeGuide))
        }
        .padding(PanelDesign.segmentPad)
        .background(Palette(scheme).shade.opacity(PanelDesign.segmentFill),
                    in: RoundedRectangle(cornerRadius: PanelDesign.segmentRadius))
        .disabled(guide.isCoreLost)
        .accessibilityElement(children: .contain)
        .accessibilityLabel(strings.copy(.mode))
    }

    private func segment(_ mode: Mode, _ title: String) -> some View {
        let chosen = guide.mode == mode

        return Button { guide.setMode(mode) } label: {
            Text(title).figtree(PanelDesign.segmentSize, .medium).lineLimit(1)
                .frame(maxWidth: .infinity).frame(height: PanelDesign.segmentHeight)
                .background(Palette(scheme).paper.opacity(chosen ? 1 : 0),
                            in: RoundedRectangle(cornerRadius: PanelDesign.segmentItemRadius))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(chosen ? .isSelected : [])
    }
}

/// One panel row that shows a setting and opens its page.
struct PanelSettingsRow: View {
    let title: String
    let value: String
    let action: () -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let palette = Palette(scheme)

        return Button(action: action) {
            HStack(spacing: PanelDesign.rowGap) {
                Text(title).figtree(PanelDesign.rowSize)
                Spacer(minLength: 0)
                HStack(spacing: PanelDesign.rowValueGap) {
                    Text(value).figtree(PanelDesign.rowValueSize)
                    IconView(.chevronRight, size: PanelDesign.chevron, weight: PanelDesign.chevronWeight,
                             color: palette.muted)
                }.foregroundStyle(palette.muted)
            }
            .frame(minHeight: PanelDesign.rowHeight)
            .contentShape(Rectangle())
        }.buttonStyle(.plain)
    }
}

/// One panel row that turns a setting on or off.
struct PanelSwitchRow: View {
    let title: String
    let on: Bool
    let action: () -> Void

    var body: some View {
        HStack(spacing: PanelDesign.rowGap) {
            Text(title).figtree(PanelDesign.rowSize)
            Spacer(minLength: 0)
            PanelToggle(on: on, label: title, action: action)
        }.frame(minHeight: PanelDesign.rowHeight)
    }
}

/// The dark primary button of the panel.
struct PanelPrimaryButton: ButtonStyle {
    @Environment(\.colorScheme) private var scheme

    func makeBody(configuration: Configuration) -> some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: PanelDesign.buttonRadius)

        return configuration.label.figtree(PanelDesign.buttonSize, .medium).lineLimit(1)
            .padding(.horizontal, PanelDesign.buttonInset + PanelDesign.border)
            .frame(height: PanelDesign.primaryButton)
            .foregroundStyle(palette.paper)
            .background(palette.ink, in: shape)
            .overlay(shape.strokeBorder(palette.ink))
            .contentShape(shape)
            .opacity(configuration.isPressed ? 0.7 : 1)
    }
}
