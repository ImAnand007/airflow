import SwiftUI

/// One of the three shortcuts of the About page.
enum AboutAction: CaseIterable {
    case tour, licenses, mcp
}

/// The mark, the name, the version and the three shortcuts of the About page.
struct AboutContent: View {
    let strings: Strings
    let act: (AboutAction) -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: Metrics.gap) {
            AboutLogo(width: Metrics.logo)
            identity
            shortcuts
        }
        .padding(.top, Metrics.top)
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var identity: some View {
        VStack(alignment: .leading, spacing: Metrics.versionTop) {
            Text(Design.brand).figtree(Metrics.nameSize, .semibold)
                .tracking(Metrics.nameSize * Design.largeTracking)
            Text(String(format: strings(AboutCopy.version), AboutVersion.current))
                .figtree(Metrics.versionSize).foregroundStyle(Palette(scheme).muted)
        }
    }

    private var shortcuts: some View {
        HStack(spacing: Metrics.buttonGap) {
            ForEach(AboutAction.allCases, id: \.self) { action in
                Button(title(action)) { act(action) }.buttonStyle(SoftButton())
            }
        }
    }

    private func title(_ action: AboutAction) -> String {
        switch action {
        case .tour: strings.copy(.tour)
        case .licenses: strings(AboutCopy.licenses)
        case .mcp: strings(AboutCopy.mcp)
        }
    }
}

private enum AboutCopy {
    static let version = Phrase("Version %@ · open source, Apache 2.0", "Versión %@ · código abierto, Apache 2.0")
    static let licenses = Phrase("Licenses", "Licencias")
    static let mcp = Phrase("Use it from another agent (MCP)", "Usar desde otro agente (MCP)")
}

private enum AboutVersion {
    static var current: String {
        Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? Metrics.fallbackVersion
    }
}

private enum Metrics {
    static let logo: CGFloat = 72
    static let nameSize: CGFloat = 20
    static let versionSize: CGFloat = 13.5
    static let versionTop: CGFloat = 4
    static let gap: CGFloat = 14
    static let top: CGFloat = 6
    static let buttonGap: CGFloat = 8
    static let fallbackVersion = "0.2.0"
}
