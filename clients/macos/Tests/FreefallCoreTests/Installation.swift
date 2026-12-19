import Foundation
import FreefallCore
import Testing

private func makeHome() throws -> URL {
    let home = FileManager.default.temporaryDirectory.appending(path: "freefall-install-\(UUID().uuidString)")
    try FileManager.default.createDirectory(at: home, withIntermediateDirectories: false)
    return home
}

private func makeExecutable(at url: URL) throws {
    try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
    try Data("fake interpreter".utf8).write(to: url)
    try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: url.path)
}

private func makeServer(in directory: URL) throws {
    let runtime = directory.appending(path: "runtime")
    try FileManager.default.createDirectory(at: runtime, withIntermediateDirectories: true)
    try Data("print('ready')\n".utf8).write(to: runtime.appending(path: "server.py"))
}

@Test func firstLaunchUsesTheInstalledReleaseInsteadOfTheCheckout() throws {
    let home = try makeHome()
    defer { try? FileManager.default.removeItem(at: home) }

    let support = CoreLocator.support(home)
    let interpreter = support.appending(path: "runtime/bin/python3")
    try makeExecutable(at: interpreter)
    try makeServer(in: support.appending(path: "core"))
    let checkout = home.appending(path: "checkout")
    try makeExecutable(at: checkout.appending(path: ".venv/bin/python"))
    try makeServer(in: checkout)
    let environment = [
        "FREEFALL_CORE_DIR": checkout.path,
        "FREEFALL_CORE_PYTHON": checkout.appending(path: ".venv/bin/python").path,
    ]

    let launch = try CoreLocator.locateProduction(environment: environment, home: home)

    #expect(launch.directory.path == support.appending(path: "core").path)
    #expect(launch.executable.path == interpreter.path)
}

@Test func anInterruptedInstallFallsBackToTheCheckout() throws {
    let home = try makeHome()
    defer { try? FileManager.default.removeItem(at: home) }

    let support = CoreLocator.support(home)
    try makeExecutable(at: support.appending(path: "runtime/bin/python3"))
    let checkout = home.appending(path: "checkout")
    try makeExecutable(at: checkout.appending(path: ".venv/bin/python"))
    try makeServer(in: checkout)
    let environment = [
        "FREEFALL_CORE_DIR": checkout.path,
        "FREEFALL_CORE_PYTHON": checkout.appending(path: ".venv/bin/python").path,
    ]

    let launch = try CoreLocator.locateProduction(environment: environment, home: home)

    #expect(launch.directory.path == checkout.path)
    #expect(launch.executable.path == checkout.appending(path: ".venv/bin/python").path)
}

@Test func aPartialInstallAloneFailsClosed() throws {
    let home = try makeHome()
    defer { try? FileManager.default.removeItem(at: home) }
    try makeExecutable(at: CoreLocator.support(home).appending(path: "runtime/bin/python3"))

    #expect(throws: CoreLocator.LookupError.self) {
        try CoreLocator.locateProduction(environment: [:], home: home)
    }
}

@Test func anInstallWithANonExecutableInterpreterIsNotUsed() throws {
    let home = try makeHome()
    defer { try? FileManager.default.removeItem(at: home) }

    let support = CoreLocator.support(home)
    let interpreter = support.appending(path: "runtime/bin/python3")
    try makeExecutable(at: interpreter)
    try FileManager.default.setAttributes([.posixPermissions: 0o644], ofItemAtPath: interpreter.path)
    try makeServer(in: support.appending(path: "core"))

    #expect(throws: CoreLocator.LookupError.self) {
        try CoreLocator.locateProduction(environment: [:], home: home)
    }
}

@Test func aFailedUpdateKeepsTheLegacyInstallationUsable() throws {
    let home = try makeHome()
    defer { try? FileManager.default.removeItem(at: home) }

    try makeExecutable(at: CoreLocator.support(home).appending(path: "runtime/bin/python3"))
    let legacy = home.appending(path: "Library/Application Support/che/runtime")
    let interpreter = legacy.appending(path: "bin/python3")
    try makeExecutable(at: interpreter)
    try makeServer(in: legacy.appending(path: "che"))

    let launch = try CoreLocator.locateProduction(environment: [:], home: home)

    #expect(launch.directory.path == legacy.appending(path: "che").path)
    #expect(launch.executable.path == interpreter.path)
}

@Test func aCompleteOlderLayoutIsStillLocated() throws {
    let home = try makeHome()
    defer { try? FileManager.default.removeItem(at: home) }

    let runtime = CoreLocator.support(home).appending(path: "runtime")
    let interpreter = runtime.appending(path: "python/bin/python3")
    try makeExecutable(at: interpreter)
    try makeServer(in: runtime)

    let launch = try CoreLocator.locateProduction(environment: [:], home: home)

    #expect(launch.directory.path == runtime.path)
    #expect(launch.executable.path == interpreter.path)
}

@Test func anInstalledPackageMainEntryIsAcceptedAsAServerModule() throws {
    let home = try makeHome()
    defer { try? FileManager.default.removeItem(at: home) }

    let support = CoreLocator.support(home)
    let interpreter = support.appending(path: "runtime/venv/bin/python")
    try makeExecutable(at: interpreter)
    let module = support.appending(path: "core/runtime/server")
    try FileManager.default.createDirectory(at: module, withIntermediateDirectories: true)
    try Data("print('ready')\n".utf8).write(to: module.appending(path: "__main__.py"))

    let launch = try CoreLocator.locateProduction(environment: [:], home: home)

    #expect(launch.directory.path == support.appending(path: "core").path)
    #expect(launch.executable.path == interpreter.path)
}
