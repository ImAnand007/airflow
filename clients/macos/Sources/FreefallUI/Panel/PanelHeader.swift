import SwiftUI

/// The cloud, the name, the line under it and the switch of the panel.
struct PanelHeader: View {
    let subtitle: String
    var toggle: PanelToggle?
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        HStack(spacing: PanelDesign.headerGap) {
            Logo(PanelDesign.logo)
            VStack(alignment: .leading, spacing: PanelDesign.subtitleTop) {
                Text(Design.brand).figtree(PanelDesign.titleSize, .semibold).tracking(
                    PanelDesign.titleSize * PanelDesign.titleTracking)
                Text(verbatim: subtitle).figtree(PanelDesign.subtitleSize).foregroundStyle(Palette(scheme).muted)
            }
            Spacer(minLength: 0)
            if let toggle { toggle }
        }
    }
}
