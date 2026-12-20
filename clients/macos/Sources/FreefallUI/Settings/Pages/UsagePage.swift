import SwiftUI

struct UsagePage: View {
    let guide: Guide

    var body: some View {
        SettingsScaffold(.usage, strings: guide.strings) {
            UsageDashboard(strings: guide.strings)
        }
    }
}
