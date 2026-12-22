import AirflowProtocol
import SwiftUI

/// Whether the skills that came with Airflow are known, and how many of them can run here.
struct ShippedSection: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    private var strings: Strings { guide.strings }
    private var isOn: Bool { guide.status.settings?.shippedSkills ?? true }

    var body: some View {
        SettingsSection(strings(LearnedWording.shippedHeading)) {
            SettingsCard {
                SettingsRow(strings(LearnedWording.useShipped), hint: strings(LearnedWording.useShippedHint),
                            last: true) {
                    if let count = LearnedWording.shipped(guide.status.learned, isOn: isOn) {
                        Text(strings(count)).figtree(Design.TypeSize.caption)
                            .foregroundStyle(Palette(scheme).muted).fixedSize()
                    }
                    Flip(on: isOn, label: strings(LearnedWording.useShipped)) {
                        Task { await guide.select(Changes(\.shippedSkills, !isOn)) }
                    }.disabled(guide.isCoreLost)
                }
            }
        }
        .onChange(of: isOn) {
            Task { await guide.listLearned() }
        }
    }
}
