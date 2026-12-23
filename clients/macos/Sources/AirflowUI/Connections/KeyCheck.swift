import Foundation

/// The free request that tells whether a provider accepts a key.
struct KeyCheck {
    let url: URL
    let headers: [(name: String, value: String)]

    /// The check of one connection, nil for a provider that tells nothing about a key without charging.
    init?(connection: ConnectionID, key: String) {
        guard let address = Self.addresses[connection.rawValue], let url = URL(string: address) else { return nil }

        self.url = url
        headers = switch connection.rawValue {
        case "gemini": [("x-goog-api-key", key)]
        case "anthropic": [("x-api-key", key), ("anthropic-version", "2023-06-01")]
        default: [("Authorization", "Bearer \(key)")]
        }
    }

    /// Whether the provider can tell if a key works.
    static func exists(for connection: String) -> Bool {
        addresses[connection] != nil
    }

    static let addresses = [
        "key": "https://openrouter.ai/api/v1/key",
        "gemini": "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
        "vercel": "https://ai-gateway.vercel.sh/v1/credits",
        "openai": "https://api.openai.com/v1/models",
        "anthropic": "https://api.anthropic.com/v1/models",
        "deepseek": "https://api.deepseek.com/v1/models",
        "groq": "https://api.groq.com/openai/v1/models",
        "xai": "https://api.x.ai/v1/models",
        "mistral": "https://api.mistral.ai/v1/models",
        "together": "https://api.together.xyz/v1/models",
        "fireworks": "https://api.fireworks.ai/inference/v1/models",
        "cerebras": "https://api.cerebras.ai/v1/models",
        "huggingface": "https://huggingface.co/api/whoami-v2",
    ]
}
