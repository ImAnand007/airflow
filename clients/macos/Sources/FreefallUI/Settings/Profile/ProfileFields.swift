import SwiftUI

/// The card that holds the four details, laid out in two equal columns.
struct ProfileFields: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: Metrics.radius)

        return LazyVGrid(columns: columns, spacing: Metrics.gap) {
            ForEach(Profile.Field.allCases, id: \.self) { field in
                ProfileField(field: field, guide: guide)
            }
        }
        .padding(Metrics.padding).padding(Metrics.borderWidth)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(palette.paper.opacity(Metrics.fill), in: shape)
        .overlay(shape.strokeBorder(palette.shade.opacity(Metrics.borderAlpha)))
    }

    private var columns: [GridItem] {
        [GridItem(.flexible(), spacing: Metrics.gap), GridItem(.flexible())]
    }

    private enum Metrics {
        static let radius: CGFloat = 14
        static let padding: CGFloat = 16
        static let gap: CGFloat = 12
        static let fill = 0.62
        static let borderWidth: CGFloat = 1
        static let borderAlpha = 0.08
    }
}
