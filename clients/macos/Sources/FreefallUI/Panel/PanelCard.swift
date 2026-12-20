import SwiftUI

extension View {
    /// A line box of the design's height: Figtree's own line box is a little shorter than the design's.
    func panelLineHeight(_ multiplier: Double, size: CGFloat) -> some View {
        let extra = max(0, size * multiplier - PanelDesign.lineBox(size))
        return lineSpacing(extra).padding(.vertical, extra / 2)
    }
}

/// The recessed card the panel groups a request and its steps in.
struct PanelCard<Content: View>: View {
    @ViewBuilder let content: () -> Content
    @Environment(\.colorScheme) private var scheme

    init(@ViewBuilder content: @escaping () -> Content) { self.content = content }

    var body: some View {
        VStack(alignment: .leading, spacing: PanelDesign.cardGap, content: content)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(PanelDesign.cardPadding)
            .background(Palette(scheme).shade.opacity(PanelDesign.cardFill),
                        in: RoundedRectangle(cornerRadius: PanelDesign.cardRadius))
    }
}

/// One line of small grey copy inside the panel.
struct PanelCaption: View {
    let text: String
    @Environment(\.colorScheme) private var scheme

    init(_ text: String) { self.text = text }

    var body: some View {
        Text(verbatim: text).figtree(PanelDesign.labelSize)
            .panelLineHeight(PanelDesign.labelLineHeight, size: PanelDesign.labelSize)
            .foregroundStyle(Palette(scheme).muted)
            .fixedSize(horizontal: false, vertical: true)
    }
}

/// The words of the request or the reply, between guillemets where the panel adds them.
struct PanelQuote: View {
    let text: String

    init(_ text: String) { self.text = text }

    var body: some View {
        Text(verbatim: text).figtree(PanelDesign.quoteSize, .medium)
            .panelLineHeight(PanelDesign.quoteLineHeight, size: PanelDesign.quoteSize)
            .fixedSize(horizontal: false, vertical: true)
    }
}

