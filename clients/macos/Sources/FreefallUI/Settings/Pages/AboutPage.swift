import SwiftUI

struct AboutPage: View {
    let guide: Guide

    var body: some View {
        SettingsScaffold(.about, strings: guide.strings) {
            LegacySettings(guide: guide).about
        }
    }
}
