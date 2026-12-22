import SwiftUI

struct ProvidersPage: View {
    let guide: Guide
    var presentation: ProviderPresentation?

    var body: some View {
        SettingsScaffold(.providers, strings: guide.strings) {
            ProvidersContent(guide: guide, presentation: presentation)
        }
    }
}
