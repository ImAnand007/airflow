import SwiftUI

struct GeneralPage: View {
    let guide: Guide

    var body: some View {
        SettingsScaffold(.general, strings: guide.strings) {
            GeneralContent(guide: guide)
        }
    }
}
