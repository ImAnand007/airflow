import FreefallProtocol
import SwiftUI

extension Account {
    var logoName: String? {
        switch self {
        case .chatgpt: "openai"
        case .claude: "claude-color"
        case .gemini: "gemini-color"
        case .key: "openrouter"
        case .vercel: "vercel"
        case .auto, .none: nil
        }
    }
}

struct ProviderLogo: View {
    let account: Account

    var body: some View {
        if let name = account.logoName,
           let logo = NSImage(contentsOf: Design.resources.appending(path: "Providers/\(name).png")) {
            Image(nsImage: logo)
                .renderingMode(name.hasSuffix("-color") ? .original : .template)
                .resizable().scaledToFit().frame(width: 20, height: 20)
                .foregroundStyle(.primary).accessibilityHidden(true)
        }
    }
}
