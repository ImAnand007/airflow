import Foundation

extension Installer {
    /// Remove the stages and payloads a quit or a crash left behind, and keep what this release can resume.
    func removeLeftovers(keeping items: [Manifest.Item]) async throws {
        let resumable = Set(items.map(\.sha256))
        let folders = try Set([root] + items.map { try destination($0).deletingLastPathComponent() })

        for folder in folders where FileManager.default.fileExists(atPath: folder.path) {
            let names = try FileManager.default.contentsOfDirectory(atPath: folder.path)
            for name in names where Self.isLeftover(name, resumable: resumable) {
                // A leftover that cannot be removed only costs space, so it must not stop the installation.
                _ = try? FileManager.default.removeItem(at: folder.appending(path: name))
            }
        }
    }

    private static func isLeftover(_ name: String, resumable: Set<String>) -> Bool {
        guard name.hasPrefix(".") else { return false }
        let parts = name.dropFirst().split(separator: ".", maxSplits: 1).map(String.init)
        guard let owner = parts.first else { return false }

        if UUID(uuidString: owner) != nil { return parts.count == 1 || parts[1] == "part" }
        guard owner.count == 64, owner.allSatisfy(\.isHexDigit) else { return false }
        return parts.count == 1 || !resumable.contains(owner)
    }
}
