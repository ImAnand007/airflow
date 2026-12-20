import SwiftUI

/// The About page and the sheets its shortcuts open over the settings window.
struct AboutPage: View {
    let guide: Guide
    @State private var sheet: AboutSheet?

    var body: some View {
        SettingsScaffold(.about, strings: guide.strings) {
            AboutContent(strings: guide.strings) { action in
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
