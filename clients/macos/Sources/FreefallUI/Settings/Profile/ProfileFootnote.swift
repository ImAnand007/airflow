import SwiftUI

/// The line under the card that explains the marker Freefall replaces.
struct ProfileFootnote: View {
    let strings: Strings
    @Environment(\.colorScheme) private var scheme

    private enum Text {
        static let before = Phrase("The model writes a marker like ",
                                   "El modelo escribe un marcador como ")
        static let marker = Phrase("{me.email}", "{me.email}")
        static let after = Phrase(
            " and I put the value on this Mac. Once written, your details stay visible in the window.",
            " y yo pongo el valor en esta Mac. Una vez escritos, tus datos quedan visibles en la ventana.")
    }

    var body: some View {
        line.lineHeight(Metrics.lineHeight, size: Metrics.size)
            .foregroundStyle(Palette(scheme).muted)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var line: SwiftUI.Text {
        SwiftUI.Text(strings(Text.before)).font(.custom(Design.family, fixedSize: Metrics.size))
            + SwiftUI.Text(strings(Text.marker)).font(.system(size: Metrics.markerSize, design: .monospaced))
            + SwiftUI.Text(strings(Text.after)).font(.custom(Design.family, fixedSize: Metrics.size))
    }

    private enum Metrics {
        static let size: CGFloat = 12.5
        static let markerSize: CGFloat = 12
        static let lineHeight = 1.5
    }
}
