import SwiftUI

/// The body of the privacy page: what leaves, the private places and the history.
struct PrivacyContent: View {
    let guide: Guide

    var body: some View {
        VStack(alignment: .leading, spacing: SettingsDesign.pageGap) {
            PrivacySummary(guide: guide)
            SettingsSection(guide.strings(Text.places)) {
                PrivacyPlaces(guide: guide)
            }
            PrivacyHistory(guide: guide)
        }.frame(maxWidth: .infinity, alignment: .topLeading)
    }
}

private enum Text {
    static let places = Phrase("Private places", "Lugares privados")
}
