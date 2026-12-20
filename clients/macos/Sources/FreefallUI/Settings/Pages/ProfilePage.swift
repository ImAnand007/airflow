import SwiftUI

struct ProfilePage: View {
    let guide: Guide

    var body: some View {
        SettingsScaffold(.profile, strings: guide.strings) {
            LegacySettings(guide: guide).profile
        }
    }
}
