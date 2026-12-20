import SwiftUI

struct ProvidersPage: View {
    let guide: Guide

    var body: some View {
        SettingsScaffold(.providers, strings: guide.strings) {
            ProvidersContent(guide: guide)
        }
    }
}
