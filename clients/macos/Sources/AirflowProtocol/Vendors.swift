/// One vendor the client knows from data/providers.yaml without asking the core.
public struct KnownVendor: Equatable, Sendable {
    /// Vendor name in the registry.
    public let name: String
    /// Account the person chooses; the vendor name when the registry gives no alias.
    public let account: String
    /// Product name shown in the interface.
    public let label: String
    /// Keychain and environment name of the key, nil when the vendor takes none.
    public let keyEnv: String?
    /// Whether the vendor runs on this Mac.
    public let isLocal: Bool
    /// The model used when the person chose none, nil when one has to be chosen or the core picks it by the task.
    public var defaultModel: String?

    /// Whether the vendor is named by its vendor name or by its account name.
    public func isNamed(_ candidate: String) -> Bool {
        candidate == name || candidate == account
    }
}

/// The vendor table that mirrors data/providers.yaml; the parity test keeps the two in step.
public enum VendorRegistry {
    /// Every vendor, in the registry's order.
    public static let all: [KnownVendor] = [
        KnownVendor(name: "openrouter", account: "key", label: "OpenRouter",
                    keyEnv: "OPENROUTER_API_KEY", isLocal: false),
        KnownVendor(name: "gemini", account: "gemini", label: "Gemini",
                    keyEnv: "GEMINI_API_KEY", isLocal: false),
        KnownVendor(name: "vercel", account: "vercel", label: "Vercel AI Gateway",
                    keyEnv: "AI_GATEWAY_API_KEY", isLocal: false),
        KnownVendor(name: "openai", account: "openai", label: "OpenAI",
                    keyEnv: "OPENAI_API_KEY", isLocal: false),
        KnownVendor(name: "anthropic", account: "anthropic", label: "Anthropic",
                    keyEnv: "ANTHROPIC_API_KEY", isLocal: false, defaultModel: "claude-opus-5-5"),
        KnownVendor(name: "deepseek", account: "deepseek", label: "DeepSeek",
                    keyEnv: "DEEPSEEK_API_KEY", isLocal: false),
        KnownVendor(name: "groq", account: "groq", label: "Groq",
                    keyEnv: "GROQ_API_KEY", isLocal: false),
        KnownVendor(name: "xai", account: "xai", label: "xAI",
                    keyEnv: "XAI_API_KEY", isLocal: false),
        KnownVendor(name: "mistral", account: "mistral", label: "Mistral AI",
                    keyEnv: "MISTRAL_API_KEY", isLocal: false),
        KnownVendor(name: "together", account: "together", label: "Together AI",
                    keyEnv: "TOGETHER_API_KEY", isLocal: false),
        KnownVendor(name: "fireworks", account: "fireworks", label: "Fireworks AI",
                    keyEnv: "FIREWORKS_API_KEY", isLocal: false),
        KnownVendor(name: "cerebras", account: "cerebras", label: "Cerebras",
                    keyEnv: "CEREBRAS_API_KEY", isLocal: false),
        KnownVendor(name: "nvidia", account: "nvidia", label: "NVIDIA",
                    keyEnv: "NVIDIA_API_KEY", isLocal: false),
        KnownVendor(name: "huggingface", account: "huggingface", label: "Hugging Face",
                    keyEnv: "HF_TOKEN", isLocal: false),
        KnownVendor(name: "local", account: "local", label: "Local",
                    keyEnv: nil, isLocal: true),
        KnownVendor(name: "ollama", account: "ollama", label: "Ollama",
                    keyEnv: nil, isLocal: true),
        KnownVendor(name: "lmstudio", account: "lmstudio", label: "LM Studio",
                    keyEnv: nil, isLocal: true),
        KnownVendor(name: "vllm", account: "vllm", label: "vLLM",
                    keyEnv: nil, isLocal: true),
        KnownVendor(name: "compatible", account: "compatible", label: "Compatible",
                    keyEnv: "COMPATIBLE_API_KEY", isLocal: false),
    ]

    /// The vendor named by its vendor name or by its account name.
    public static func vendor(named name: String) -> KnownVendor? {
        all.first { $0.isNamed(name) }
    }

    /// Every key name the vendors read from the environment or Airflow's own storage.
    public static var keyNames: [String] {
        all.compactMap(\.keyEnv)
    }
}
