import FreefallCore
import Foundation
import Testing

private func temporaryHome() throws -> URL {
    let home = FileManager.default.temporaryDirectory.appending(path: "freefall-home-\(UUID().uuidString)")
    try FileManager.default.createDirectory(at: home, withIntermediateDirectories: true)
    return home
}

@Test func theNotesPathIsTheFreefallAppSupportFile() throws {
    let home = try temporaryHome()

    #expect(CoreLocator.notes(home).path
        == home.appending(path: "Library/Application Support/Freefall/app-notes.json").path)
}

@Test func theNotesPathKeepsALegacyFileWhenItIsTheOnlyOne() throws {
    let home = try temporaryHome()
    let legacy = home.appending(path: "Library/Application Support/che/app-notes.json")
    try FileManager.default.createDirectory(at: legacy.deletingLastPathComponent(),
                                            withIntermediateDirectories: true)
    try Data("{}".utf8).write(to: legacy)

    #expect(CoreLocator.notes(home) == legacy)
}
