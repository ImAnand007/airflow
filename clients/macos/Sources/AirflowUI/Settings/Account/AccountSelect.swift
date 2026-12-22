import SwiftUI

private enum Metrics {
    static let minimumWidth: CGFloat = 210
}

/// The face of a list of choices, as wide as the account page draws it at its narrowest.
struct AccountSelect<Value: Hashable>: View {
    struct Option {
        let value: Value
        let title: String
        var detail: String?
        var section: String?
    }

    let label: String
    let options: [Option]
    let selection: Value
    let select: (Value) -> Void
    @Environment(\.snapshot) private var snapshot
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let current = options.first { $0.value == selection }?.title ?? ""

        return Group {
            if snapshot {
                face(current)
            } else {
                Menu {
                    ForEach(Array(groups.enumerated()), id: \.offset) { _, group in
                        if let title = group.title {
                            Section(header: Text(title)) { items(group.options) }
                        } else {
                            items(group.options)
                        }
                    }
                } label: { face(current) }
                .menuStyle(.button).buttonStyle(.plain).menuIndicator(.hidden)
            }
        }
        .fixedSize(horizontal: true, vertical: false)
        .accessibilityLabel(label).accessibilityValue(current)
    }

    private var groups: [(title: String?, options: [Option])] {
        Self.grouped(options)
    }

    /// Consecutive options that share a section, in order. An option with no section starts or joins an
    /// untitled group; the first option always opens a group.
    static func grouped(_ options: [Option]) -> [(title: String?, options: [Option])] {
        var groups: [(title: String?, options: [Option])] = []

        for option in options {
            if let last = groups.indices.last, groups[last].title == option.section {
                groups[last].options.append(option)
            } else {
                groups.append((option.section, [option]))
            }
        }

        return groups
    }

    @ViewBuilder private func items(_ options: [Option]) -> some View {
        ForEach(options, id: \.value) { option in
            Button(option.detail ?? option.title) { select(option.value) }
        }
    }

    private func face(_ title: String) -> some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: SettingsDesign.selectRadius)

        return HStack(spacing: 0) {
            Text(title).figtree(SettingsDesign.segmentSize, .medium).lineLimit(1)
            Spacer(minLength: SettingsDesign.selectGap)
            IconView(.chevronDown, size: SettingsDesign.selectChevron, color: palette.muted)
        }
        .padding(.leading, SettingsDesign.selectLeading).padding(.trailing, SettingsDesign.selectTrailing)
        .padding(.horizontal, SettingsDesign.border)
        .frame(minWidth: Metrics.minimumWidth, alignment: .leading)
        .frame(height: SettingsDesign.selectHeight).foregroundStyle(palette.ink)
        .background(palette.paper.opacity(SettingsDesign.controlFill), in: shape)
        .overlay(shape.strokeBorder(palette.shade.opacity(SettingsDesign.controlBorder)))
        .contentShape(shape)
    }
}
