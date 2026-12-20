import SwiftUI

/// The About page and the sheets its shortcuts open over the settings window.
package struct AboutPage: View {
    let guide: Guide
    /// What the offline renderer shows in place of the app's own version; nil in the app.
    @MainActor package static var sample: AboutSample?
    @State private var sheet: AboutSheet?

    package var body: some View {
        let version = Self.sample?.version ?? AboutVersion.current

        return SettingsScaffold(.about, strings: guide.strings) {
            AboutContent(strings: guide.strings, version: version) { action in
                switch action {
                case .tour: guide.showTour?()
                case .licenses: sheet = .licenses
                case .mcp: sheet = .mcp
                }
            }
        }
        .sheet(item: $sheet) { choice in
            switch choice {
            case .licenses: AboutLicensesSheet(strings: guide.strings) { sheet = nil }
            case .mcp: AboutMCPSheet(strings: guide.strings) { sheet = nil }
            }
        }
    }
}

/// One sheet the About page can present.
enum AboutSheet: Identifiable {
    case licenses, mcp

    var id: Self { self }
}
