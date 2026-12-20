import SwiftUI

struct ScreenPage: View {
    let guide: Guide

    var body: some View {
        SettingsScaffold(.screen, strings: guide.strings) {
            EmptyView()
        }
    }
}
