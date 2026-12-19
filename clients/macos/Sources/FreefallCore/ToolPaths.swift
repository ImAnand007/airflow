import Foundation

package enum ToolPaths {
    private static let bundledCodex = [
        "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS",
        "/Applications/Codex.app/Contents/Resources"
    ]

    package static func directories(environment: [String: String], home: URL) -> [String] {
        let inherited = (environment["PATH"] ?? "").split(separator: ":").filter { $0.hasPrefix("/") }.map(String.init)
        let common = ["/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin", "/usr/bin", "/bin",
                      home.path + "/.local/bin", home.path + "/.bun/bin", home.path + "/.cargo/bin"]
        var seen = Set<String>()
        let preferred = inherited.filter { $0 != home.path + "/.bun/bin" }
        return (preferred + bundledCodex + common).filter { seen.insert($0).inserted }
    }
}
