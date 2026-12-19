import Foundation
import FreefallUI

struct ProfileStore {
    let file: URL
    private var folder: URL { file.deletingLastPathComponent() }

    func read() throws -> Profile {
        do {
            return try Profile(String(contentsOf: file, encoding: .utf8))
        } catch CocoaError.fileReadNoSuchFile {
            return Profile("")
        }
    }

    func write(_ profile: Profile) throws {
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        try profile.yaml.write(to: file, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: file.path)
    }
}
