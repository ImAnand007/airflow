import SwiftUI

/// The panel while it works: the numbered steps, what it sees and how to stop it.
struct PanelWorking: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    private var strings: Strings { guide.strings }

    var body: some View {
        VStack(alignment: .leading, spacing: PanelDesign.gap) {
            PanelStepsCard(plan: PanelPlan(guide.status))
            PanelWatchLine(guide: guide)
            HStack(spacing: PanelDesign.actionGap) {
                Button(strings.text(.stop), action: guide.stop).buttonStyle(PanelPrimaryButton())
                PanelCaption(strings.copy(.stopHint))
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
    }
}
