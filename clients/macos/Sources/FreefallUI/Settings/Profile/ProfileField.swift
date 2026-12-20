import SwiftUI

/// One detail of the profile: its label and the field that edits it.
struct ProfileField: View {
    let field: Profile.Field
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    @Environment(\.snapshot) private var snapshot

    var body: some View {
        VStack(alignment: .leading, spacing: Metrics.labelGap) {
            Text(guide.strings.copy(field.label)).figtree(Metrics.labelSize, .semibold)
                .foregroundStyle(Palette(scheme).copy)
            input
        }
    }

    @ViewBuilder private var input: some View {
        let binding = Binding(
            get: { guide.profile[field] },
            set: { text in
                guide.profile[field] = text
                guide.save?(guide.profile)
            })
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: Metrics.radius)

        Group {
            if snapshot {
                Text(binding.wrappedValue)
            } else {
                TextField("", text: binding).textFieldStyle(.plain)
                    .accessibilityLabel(guide.strings.copy(field.label))
            }
        }
        .figtree(Metrics.size).foregroundStyle(palette.ink).lineLimit(1)
        .padding(.horizontal, Metrics.inset + Metrics.borderWidth)
        .frame(maxWidth: .infinity, alignment: .leading).frame(height: Metrics.height)
        .background(palette.paper.opacity(Metrics.fill), in: shape)
        .overlay(shape.strokeBorder(palette.shade.opacity(Metrics.border)))
    }

    private enum Metrics {
        static let height: CGFloat = 40
        static let radius: CGFloat = 10
        static let inset: CGFloat = 12
        static let borderWidth: CGFloat = 1
        static let size: CGFloat = 14
        static let labelSize: CGFloat = 12.5
        static let labelGap: CGFloat = 5
        static let fill = 0.8
        static let border = 0.16
    }
}
