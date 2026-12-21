import Foundation
import FreefallProtocol
import SwiftUI

enum ProviderLogoAsset: Equatable {
    case image(String)
    case symbol(String)
    case monogram(String)
}

extension Account {
    /// The bundled logo file stem for the account, or nil when no file applies.
    var logoName: String? {
        switch providerBaseName {
        case "key", "openrouter": "openrouter"
        case "chatgpt", "openai": "openai"
        case "claude", "anthropic": "claude-color"
        case "gemini": "gemini-color"
        case "vercel": "vercel"
        case "deepseek": "deepseek-color"
        case "groq": "groq"
        case "xai": "xai"
        case "mistral": "mistral-color"
        case "together": "together-color"
        case "fireworks": "fireworks-color"
        case "cerebras": "cerebras-color"
        case "nvidia": "nvidia-color"
        case "huggingface": "huggingface-color"
        case "local": "llamacpp-color"
        case "ollama": "ollama"
        case "lmstudio": "lmstudio"
        case "vllm": "vllm-color"
        default: nil
        }
    }

    /// Whether the account names the catch-all compatible endpoint.
    var isCompatibleProvider: Bool {
        providerBaseName == "compatible"
    }

    /// The fallback letter shown when no logo file is available.
    var providerInitial: String {
        guard let first = providerBaseName.first else { return "?" }

        return String(first).uppercased()
    }

    private var providerBaseName: String {
        let base = rawValue.split(separator: ":", maxSplits: 1).first.map(String.init) ?? rawValue

        return base.lowercased()
    }
}

struct ProviderLogo: View {
    let account: Account
    var size: CGFloat = 20
    var directory: URL = Design.resources.appending(path: "Providers")
    @Environment(\.colorScheme) private var scheme

    /// Resolves the artwork for an account, falling back when its file is absent.
    nonisolated static func asset(for account: Account, hasImage: (String) -> Bool) -> ProviderLogoAsset {
        if account.isCompatibleProvider { return .symbol(Metrics.compatibleSymbol) }
        if let name = account.logoName, hasImage(name) { return .image(name) }

        return .monogram(account.providerInitial)
    }

    var body: some View {
        let logo = loadedImage
        let resolved = ProviderLogo.asset(for: account) { _ in logo != nil }

        artwork(resolved, logo: logo)
            .frame(width: size, height: size)
            .accessibilityHidden(true)
    }

    private var loadedImage: NSImage? {
        guard let name = account.logoName else { return nil }

        return NSImage(contentsOf: directory.appending(path: "\(name).png"))
    }

    @ViewBuilder
    private func artwork(_ asset: ProviderLogoAsset, logo: NSImage?) -> some View {
        switch asset {
        case .image(let name):
            if let logo {
                logoImage(logo, name: name)
            } else {
                monogram(account.providerInitial)
            }
        case .symbol(let name):
            Image(systemName: name)
                .font(.system(size: size * Metrics.symbolScale, weight: .medium))
                .foregroundStyle(Palette(scheme).ink)
        case .monogram(let initial):
            monogram(initial)
        }
    }

    private func logoImage(_ logo: NSImage, name: String) -> some View {
        Image(nsImage: logo)
            .renderingMode(name.hasSuffix("-color") ? .original : .template)
            .resizable().scaledToFit()
            .foregroundStyle(Palette(scheme).ink)
    }

    private func monogram(_ initial: String) -> some View {
        let shape = RoundedRectangle(cornerRadius: size * Metrics.monogramRadius, style: .continuous)

        return ZStack {
            shape.fill(Palette(scheme).shade.opacity(Metrics.monogramFill))
            Text(initial)
                .font(.system(size: size * Metrics.monogramSize, weight: .semibold, design: .rounded))
                .foregroundStyle(Palette(scheme).ink)
        }
    }
}

private enum Metrics {
    static let compatibleSymbol = "powerplug"
    static let symbolScale: CGFloat = 0.82
    static let monogramRadius: CGFloat = 0.28
    static let monogramSize: CGFloat = 0.54
    static let monogramFill = 0.08
}
