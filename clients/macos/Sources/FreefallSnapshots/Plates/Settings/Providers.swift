import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import SwiftUI

extension Gallery {
    /// The state the design draws on the providers settings page.
    static func providersSample() throws -> Guide {
        let guide = try sample()
        guide.status.apply(try decode(designSettings))
        guide.status.apply(try decode(designAccounts))
        ProviderSamples.connections = [Account.claude.rawValue: .connected,
                                       Account.chatgpt.rawValue: .signedOut]
        return guide
    }

    private static let designSettings = #"{"v":1,"type":"settings","settings":{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"key"}}"#

    private static let designAccounts = #"{"v":1,"type":"accounts","accounts":{"claude":true,"chatgpt":false,"key":true,"vendors":["#
        + #"{"name":"key","key_env":"OPENROUTER_API_KEY","local":false,"usable":true},"#
        + #"{"name":"openai","key_env":"OPENAI_API_KEY","local":false,"usable":false},"#
        + #"{"name":"anthropic","key_env":"ANTHROPIC_API_KEY","local":false,"usable":false},"#
        + #"{"name":"gemini","key_env":"GEMINI_API_KEY","local":false,"usable":false},"#
        + #"{"name":"deepseek","key_env":"DEEPSEEK_API_KEY","local":false,"usable":false},"#
        + #"{"name":"groq","key_env":"GROQ_API_KEY","local":false,"usable":true},"#
        + #"{"name":"xai","key_env":"XAI_API_KEY","local":false,"usable":false},"#
        + #"{"name":"mistral","key_env":"MISTRAL_API_KEY","local":false,"usable":false},"#
        + #"{"name":"together","key_env":"TOGETHER_API_KEY","local":false,"usable":false},"#
        + #"{"name":"fireworks","key_env":"FIREWORKS_API_KEY","local":false,"usable":false},"#
        + #"{"name":"cerebras","key_env":"CEREBRAS_API_KEY","local":false,"usable":false},"#
        + #"{"name":"nvidia","key_env":"NVIDIA_API_KEY","local":false,"usable":false},"#
        + #"{"name":"huggingface","key_env":"HF_TOKEN","local":false,"usable":false},"#
        + #"{"name":"vercel","key_env":"AI_GATEWAY_API_KEY","local":false,"usable":false},"#
        + #"{"name":"compatible","key_env":"COMPATIBLE_API_KEY","local":false,"usable":false},"#
        + #"{"name":"ollama","key_env":null,"local":true,"usable":true},"#
        + #"{"name":"lmstudio","key_env":null,"local":true,"usable":false},"#
        + #"{"name":"vllm","key_env":null,"local":true,"usable":false},"#
        + #"{"name":"local","key_env":null,"local":true,"usable":false}]}}"#
}
