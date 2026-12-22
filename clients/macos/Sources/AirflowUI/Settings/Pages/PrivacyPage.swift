import SwiftUI

struct PrivacyPage: View {
    let guide: Guide

    var body: some View {
        SettingsScaffold(.privacy, strings: guide.strings) {
            PrivacyContent(guide: guide)
        }
    }
}
