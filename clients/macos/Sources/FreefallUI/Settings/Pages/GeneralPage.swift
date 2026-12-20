import SwiftUI

struct GeneralPage: View {
    let guide: Guide

    var body: some View {
        SettingsScaffold(.general, strings: guide.strings) {
            General(guide: guide)
        }
    }
}
