import SwiftUI

/// The body of the privacy page: what leaves and the history.
struct PrivacyContent: View {
    let guide: Guide

    var body: some View {
        VStack(alignment: .leading, spacing: SettingsDesign.pageGap) {
            PrivacySummary(guide: guide)
            PrivacyHistory(guide: guide)
        }.frame(maxWidth: .infinity, alignment: .topLeading)
    }
}
