import SwiftUI

/// The details Freefall fills into forms on this Mac.
struct ProfilePage: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        SettingsScaffold(.profile, strings: guide.strings) {
            VStack(alignment: .leading, spacing: Metrics.gap) {
                ProfileFields(guide: guide)
                ProfileFootnote(strings: guide.strings)
                if guide.profileError {
                    FlowText(guide.strings.copy(.fileError), size: Metrics.errorSize)
                        .foregroundStyle(Palette(scheme).failure)
                }
            }
        }
    }

    private enum Metrics {
        static let gap: CGFloat = 14
        static let errorSize: CGFloat = 12.5
    }
}
