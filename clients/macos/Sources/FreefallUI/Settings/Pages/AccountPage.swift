import SwiftUI

struct AccountPage: View {
    let guide: Guide

    var body: some View {
        SettingsScaffold(.account, strings: guide.strings) {
            Planner(guide: guide)
        }
    }
}
