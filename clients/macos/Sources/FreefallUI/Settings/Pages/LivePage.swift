import SwiftUI

struct LivePage: View {
    let guide: Guide

    var body: some View {
        SettingsScaffold(.live, strings: guide.strings) {
            EmptyView()
        }
    }
}
