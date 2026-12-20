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
        SwiftUI.Text(line)
            .lineSpacing(Metrics.leading)
            .padding(.vertical, Metrics.halfLeading)
            .foregroundStyle(Palette(scheme).muted)
            .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var line: AttributedString {
        var before = AttributedString(strings(Text.before))
        before.font = .custom(Design.family, fixedSize: Metrics.size)
        var marker = AttributedString(strings(Text.marker))
        marker.font = .custom(Metrics.markerFamily, fixedSize: Metrics.markerSize)
        var after = AttributedString(strings(Text.after))
        after.font = .custom(Design.family, fixedSize: Metrics.size)
        return before + marker + after
    }

    private enum Metrics {
        static let size: CGFloat = 12.5
        static let markerSize: CGFloat = 12
        static let markerFamily = "Menlo"
        static let lineHeight = 1.5
        static let leading: CGFloat = (lineHeight - 1.2) * size
        /// The design puts the first baseline a half leading and Figtree's hhea ascent below the paragraph top.
        static let firstBaseline: CGFloat = leading / 2 + Figtree.ascent * size
        /// SwiftUI sits that baseline on Figtree's Windows ascent, which is higher, so the padding is smaller.
        static let halfLeading: CGFloat = firstBaseline - Figtree.windowsAscent * size
    }
}

/// Figtree's own vertical metrics, in em, as SwiftUI and the design's renderer each read them.
private enum Figtree {
    static let ascent = 0.95
    static let windowsAscent = 0.979
}
