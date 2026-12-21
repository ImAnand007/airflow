import SwiftUI

/// A plain note that stands beside the page, before the person relies on the feature.
struct LiveNotice: View {
    let strings: Strings
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let palette = Palette(scheme)

        return VStack(alignment: .leading, spacing: Metrics.copyGap) {
            HStack(alignment: .top, spacing: Metrics.gap) {
                IconView(.about, size: Metrics.icon, weight: Metrics.stroke, color: palette.copy)
                FlowText(strings(Text.notice), size: Metrics.size, lineHeight: Metrics.lineHeight)
            }
            FlowText(strings.liveHowToNotice, size: Metrics.size, lineHeight: Metrics.lineHeight)
            FlowText(strings.livePrivacyNotice, size: Metrics.size, lineHeight: Metrics.lineHeight)
        }
        .foregroundStyle(palette.copy)
        .padding(Metrics.padding)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(palette.shade.opacity(Metrics.fill), in: RoundedRectangle(cornerRadius: Metrics.radius))
    }
}

private enum Text {
    static let notice = Phrase(
        "New feature: we have not tried it against the real services yet. With the conversation on, "
            + "the hold key and the phrase stop being used.",
        "Función nueva: todavía no la probamos contra los servicios reales. Con la conversación "
            + "encendida, la tecla para hablar y la frase dejan de usarse.")
}

private enum Metrics {
    static let gap: CGFloat = 10
    static let copyGap: CGFloat = 8
    static let icon: CGFloat = 16
    static let stroke: CGFloat = 1.7
    static let size: CGFloat = 12.5
    static let lineHeight = 1.45
    static let fill = 0.05
    static let radius: CGFloat = 12
    static let padding = EdgeInsets(top: 11, leading: 14, bottom: 11, trailing: 14)
}
