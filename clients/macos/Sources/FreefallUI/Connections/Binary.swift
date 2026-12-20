import Foundation
import FreefallCore
import FreefallProtocol

package protocol BinaryLocating: Sendable {
    /// Finds one executable by name in the search path, or returns nil when it is absent.
    func locate(_ name: String) -> String?
}

package struct SystemBinaryLocator: BinaryLocating, Sendable {
    private let searchDirectories: [String]
    private let isExecutable: @Sendable (String) -> Bool

    package init(
        environment: [String: String] = ProcessInfo.processInfo.environment,
        homeDirectory: URL = FileManager.default.homeDirectoryForCurrentUser,
        isExecutable: @escaping @Sendable (String) -> Bool = { FileManager.default.isExecutableFile(atPath: $0) }
    ) {
        searchDirectories = Self.searchDirectories(environment: environment, homeDirectory: homeDirectory)
        self.isExecutable = isExecutable
    }

    package func locate(_ name: String) -> String? {
        guard !name.isEmpty, !name.contains("/") else { return nil }

        for directory in searchDirectories {
            let candidate = directory.hasSuffix("/") ? directory + name : directory + "/" + name
            if isExecutable(candidate) { return candidate }
        }

        return nil
    }

    /// Builds the executable search path: the environment's PATH plus macOS application tool folders.
    package static func searchDirectories(environment: [String: String], homeDirectory: URL) -> [String] {
        ToolPaths.directories(environment: environment, home: homeDirectory)
    }
}

package enum CommandEnvironment {
    private static let subscriptionNames = [
        "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CODEX_API_KEY",
        "OPENAI_BASE_URL", "CLAUDE_CODE_OAUTH_TOKEN",
    ]

    private static var secretNames: [String] {
        VendorRegistry.keyNames + subscriptionNames
    }

    /// Copies the environment with the augmented Mac search path and without Freefall or provider keys.
    package static func child(from environment: [String: String]) -> [String: String] {
        let homePath = environment["HOME"] ?? FileManager.default.homeDirectoryForCurrentUser.path
        let directories = SystemBinaryLocator.searchDirectories(
            environment: environment,
            homeDirectory: URL(fileURLWithPath: homePath, isDirectory: true)
        )
        var child = environment
        child["PATH"] = directories.joined(separator: ":")

        for name in secretNames {
            child.removeValue(forKey: name)
        }

        return child
    }
}
