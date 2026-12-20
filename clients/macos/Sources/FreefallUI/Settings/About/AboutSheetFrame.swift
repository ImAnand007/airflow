import SwiftUI

/// The frame both sheets of the About page share: a title, a hint, a close button and the body.
struct AboutSheetFrame<Content: View>: View {
    let title: String
    let hint: String
    let close: String
    let height: CGFloat
    let dismiss: () -> Void
    @ViewBuilder let content: () -> Content
    @Environment(\.colorScheme) private var scheme

    init(title: String, hint: String, close: String, height: CGFloat,
         dismiss: @escaping () -> Void, @ViewBuilder content: @escaping () -> Content) {
        self.title = title
        self.hint = hint
        self.close = close
        self.height = height
        self.dismiss = dismiss
        self.content = content
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Metrics.gap) {
            HStack(alignment: .top, spacing: Metrics.headGap) {
                head
                Spacer(minLength: 0)
                Button(close, action: dismiss).buttonStyle(SoftButton(height: SettingsDesign.smallButtonHeight))
            }
            content()
        }
        .padding(SettingsDesign.contentPadding)
        .frame(width: Metrics.width, height: height, alignment: .topLeading)
        .foregroundStyle(Palette(scheme).ink)
    }

    private var head: some View {
        VStack(alignment: .leading, spacing: SettingsDesign.hintTop) {
            Text(title).figtree(SettingsDesign.titleSize, .semibold)
                .tracking(SettingsDesign.titleSize * Design.largeTracking)
                .accessibilityAddTraits(.isHeader)
            Text(hint).figtree(SettingsDesign.hintSize)
                .lineHeight(SettingsDesign.hintLineHeight, size: SettingsDesign.hintSize)
                .foregroundStyle(Palette(scheme).muted)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

private enum Metrics {
    static let width: CGFloat = 620
    static let gap: CGFloat = 14
    static let headGap: CGFloat = 16
}
