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
