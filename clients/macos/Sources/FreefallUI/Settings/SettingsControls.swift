import SwiftUI

/// The bordered button of the settings pages, in its two heights.
struct SoftButton: ButtonStyle {
    var height = SettingsDesign.buttonHeight
    @Environment(\.colorScheme) private var scheme
    @Environment(\.isEnabled) private var enabled

    func makeBody(configuration: Configuration) -> some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: SettingsDesign.buttonRadius)

        return configuration.label.figtree(SettingsDesign.buttonSize, .medium).lineLimit(1)
            .padding(.horizontal, SettingsDesign.buttonInset + SettingsDesign.border).frame(height: height)
            .foregroundStyle(palette.ink)
            .background(palette.paper.opacity(SettingsDesign.controlFill), in: shape)
            .overlay(shape.strokeBorder(palette.shade.opacity(SettingsDesign.controlBorder)))
            .contentShape(shape)
            .opacity(configuration.isPressed ? 0.7 : enabled ? 1 : 0.5)
    }
}

/// The face of a control that opens a list: the current choice and a chevron.
struct SelectLabel: View {
    let title: String
    @Environment(\.colorScheme) private var scheme

    init(_ title: String) { self.title = title }

    var body: some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: SettingsDesign.selectRadius)

        return HStack(spacing: SettingsDesign.selectGap) {
            Text(title).figtree(SettingsDesign.segmentSize, .medium).lineLimit(1)
            IconView(.chevronDown, size: SettingsDesign.selectChevron, color: palette.muted)
        }
        .padding(.leading, SettingsDesign.selectLeading).padding(.trailing, SettingsDesign.selectTrailing)
        .padding(.horizontal, SettingsDesign.border).frame(height: SettingsDesign.selectHeight).foregroundStyle(palette.ink)
        .background(palette.paper.opacity(SettingsDesign.controlFill), in: shape)
        .overlay(shape.strokeBorder(palette.shade.opacity(SettingsDesign.controlBorder)))
        .contentShape(shape)
    }
}

/// A list of choices behind a select face.
struct SettingsMenu<Value: Hashable>: View {
    let label: String
    let options: [(value: Value, title: String)]
    let selection: Value
    let select: (Value) -> Void
    @Environment(\.snapshot) private var snapshot

    var body: some View {
        let current = options.first { $0.value == selection }?.title ?? ""

        return Group {
            if snapshot { SelectLabel(current) } else {
                Menu {
                    ForEach(options, id: \.value) { option in
                        Button(option.title) { select(option.value) }
                    }
                } label: { SelectLabel(current) }
                .menuStyle(.button).buttonStyle(.plain).menuIndicator(.hidden).fixedSize()
            }
        }.accessibilityLabel(label).accessibilityValue(current)
    }
}

/// The recessed strip of exclusive choices.
struct SettingsSegmented<Value: Hashable>: View {
    let label: String
    let options: [(value: Value, title: String)]
    let selection: Value
    let select: (Value) -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let palette = Palette(scheme)

        return HStack(spacing: 0) {
            ForEach(options, id: \.value) { option in
                let chosen = option.value == selection
                Button { select(option.value) } label: {
                    Text(option.title).figtree(SettingsDesign.segmentSize, .medium).lineLimit(1)
                        .padding(.horizontal, SettingsDesign.segmentInset).frame(height: SettingsDesign.segmentHeight)
                        .background(palette.paper.opacity(chosen ? 1 : 0),
                                    in: RoundedRectangle(cornerRadius: SettingsDesign.segmentRadius))
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain).accessibilityAddTraits(chosen ? .isSelected : [])
            }
        }
        .padding(SettingsDesign.segmentedPadding)
        .background(palette.shade.opacity(SettingsDesign.divider),
                    in: RoundedRectangle(cornerRadius: SettingsDesign.segmentedRadius))
        .fixedSize().accessibilityElement(children: .contain).accessibilityLabel(label)
    }
}

/// A short state beside a row: a dot and a word on a tinted capsule.
struct StatusPill: View {
    enum Tone { case good, neutral, caution, accent }

    let text: String
    var tone = Tone.neutral
    var dot = true
    @Environment(\.colorScheme) private var scheme

    init(_ text: String, tone: Tone = .neutral, dot: Bool = true) {
        self.text = text
        self.tone = tone
        self.dot = dot
    }

    var body: some View {
        let colors = colors(Palette(scheme))

        return HStack(spacing: SettingsDesign.pillGap) {
            if dot { Circle().fill(colors.ink).frame(width: SettingsDesign.pillDot, height: SettingsDesign.pillDot) }
            Text(text).figtree(SettingsDesign.pillSize, .semibold).lineLimit(1)
        }
        .padding(.horizontal, SettingsDesign.pillInset).frame(height: SettingsDesign.pillHeight)
        .foregroundStyle(colors.ink).background(colors.fill, in: Capsule()).fixedSize()
    }

    private func colors(_ palette: Palette) -> (ink: Color, fill: Color) {
        switch tone {
        case .good: (palette.success, palette.success.opacity(0.10))
        case .neutral: (palette.copy, palette.shade.opacity(0.06))
        case .caution: (palette.dark ? .yellow : SettingsDesign.caution, SettingsDesign.amber.opacity(0.18))
        case .accent: (palette.dark ? Design.orange : SettingsDesign.burnt, Design.accent.opacity(0.14))
        }
    }
}

/// One of a few exclusive choices drawn as a card with a line of explanation.
struct ChoiceCard: View {
    let title: String
    let hint: String
    let selected: Bool
    let action: () -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: SettingsDesign.choiceRadius)
        let border = selected ? Design.accent : palette.shade.opacity(SettingsDesign.choiceIdle)

        return Button(action: action) {
            VStack(alignment: .leading, spacing: SettingsDesign.choiceHintTop) {
                Text(title).figtree(SettingsDesign.rowTitle, .semibold)
                Text(hint).figtree(SettingsDesign.rowHint)
                    .lineHeight(SettingsDesign.rowHintLineHeight, size: SettingsDesign.rowHint)
                    .foregroundStyle(palette.muted).fixedSize(horizontal: false, vertical: true)
            }
            .multilineTextAlignment(.leading).padding(SettingsDesign.choicePadding)
            .padding(SettingsDesign.choiceBorder)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .background(palette.paper.opacity(SettingsDesign.controlFill), in: shape)
            .overlay(shape.strokeBorder(border, lineWidth: SettingsDesign.choiceBorder))
            .contentShape(shape)
        }
        .buttonStyle(.plain).accessibilityAddTraits(selected ? .isSelected : [])
    }
}

/// An amber note that warns before the person relies on a setting.
struct SettingsNotice: View {
    let text: String
    var icon = Icon.warning
    @Environment(\.colorScheme) private var scheme

    init(_ text: String, icon: Icon = .warning) {
        self.text = text
        self.icon = icon
    }

    var body: some View {
        let ink = Palette(scheme).dark ? Color.yellow : SettingsDesign.caution

        return HStack(alignment: .top, spacing: SettingsDesign.noticeGap) {
            IconView(icon, color: ink)
            Text(text).figtree(SettingsDesign.rowHint)
                .lineHeight(SettingsDesign.hintLineHeight, size: SettingsDesign.rowHint)
                .fixedSize(horizontal: false, vertical: true)
        }
        .foregroundStyle(ink).padding(SettingsDesign.noticePadding)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(SettingsDesign.amber.opacity(SettingsDesign.noticeFill),
                    in: RoundedRectangle(cornerRadius: SettingsDesign.noticeRadius))
    }
}
