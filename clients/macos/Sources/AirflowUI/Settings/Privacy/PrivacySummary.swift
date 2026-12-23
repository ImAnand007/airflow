import SwiftUI

/// The two panels: what leaves this Mac with the current settings and what never does.
struct PrivacySummary: View {
    let guide: Guide

    var body: some View {
        let lines = PrivacyLines(guide.status.settings, planner: PlannerReach(guide.selectedPlanner))

        return LazyVGrid(columns: [GridItem(.flexible(), spacing: Metrics.gap), GridItem(.flexible())],
                         spacing: Metrics.gap) {
            PrivacyPanel(tone: .leaves, title: guide.strings(Text.leavesTitle),
                         lines: lines.leaves.map { guide.strings($0) })
            PrivacyPanel(tone: .stays, title: guide.strings(Text.staysTitle),
                         lines: lines.stays.map { guide.strings($0) })
        }
    }
}

/// One tinted panel of the summary, with a heading and the lines it lists.
struct PrivacyPanel: View {
    enum Tone { case leaves, stays }

    let tone: Tone
    let title: String
    let lines: [String]
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let palette = Palette(scheme)
        let ink = tone == .leaves ? leavesInk(palette) : palette.success

        return VStack(alignment: .leading, spacing: Metrics.panelGap) {
            FlowText(title, size: Metrics.titleSize, weight: .semibold)
                .foregroundStyle(ink).frame(maxWidth: .infinity, alignment: .leading)
            ForEach(lines, id: \.self) { line in
                HStack(alignment: .top, spacing: Metrics.rowGap) {
                    IconView(tone == .leaves ? .arrowRight : .check, size: Metrics.icon, color: ink)
                    FlowText(line, size: Metrics.textSize, lineHeight: Metrics.lineHeight)
                        .foregroundStyle(palette.ink)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
        }
        .padding(Metrics.padding)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(fill(palette), in: RoundedRectangle(cornerRadius: Metrics.radius))
    }

    private func fill(_ palette: Palette) -> Color {
        switch tone {
        case .leaves: SettingsDesign.amber.opacity(Metrics.leavesFill)
        case .stays: palette.success.opacity(Metrics.staysFill)
        }
    }

    private func leavesInk(_ palette: Palette) -> Color {
        palette.dark ? .yellow : SettingsDesign.caution
    }
}

private enum Metrics {
    static let gap: CGFloat = 12
    static let radius: CGFloat = 13
    /// The design pads each panel by 13; the browser rounds the panel's own line boxes, so the render lands on the half point.
    static let padding = EdgeInsets(top: 12.5, leading: 15, bottom: 12.5, trailing: 15)
    static let panelGap: CGFloat = 6
    static let rowGap: CGFloat = 8
    static let titleSize: CGFloat = 12.5
    static let textSize: CGFloat = 13
    static let lineHeight = 1.45
    static let icon: CGFloat = 15
    static let leavesFill = 0.12
    static let staysFill = 0.08
}

private enum Text {
    static let leavesTitle = Phrase("Leaves your Mac, toward the model you chose",
                                    "Sale de tu Mac, hacia el modelo que elegiste")
    static let staysTitle = Phrase("Always stays here", "Se queda siempre acá")
}

private extension Icon {
    static let arrowRight = Icon([.path("M4 12h15M13.5 6.5L19 12l-5.5 5.5")])
}
