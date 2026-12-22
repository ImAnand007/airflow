import SwiftUI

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
        FlowText(text, size: PanelDesign.labelSize, lineHeight: PanelDesign.labelLineHeight)
            .foregroundStyle(Palette(scheme).muted)
    }
}

/// The words of the request or the reply, between guillemets where the panel adds them.
struct PanelQuote: View {
    let text: String

    init(_ text: String) { self.text = text }

    var body: some View {
        FlowText(text, size: PanelDesign.quoteSize, weight: .medium, lineHeight: PanelDesign.quoteLineHeight)
    }
}

