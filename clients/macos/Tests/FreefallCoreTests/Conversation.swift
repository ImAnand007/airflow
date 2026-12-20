import FreefallCore
import FreefallProtocol
import Foundation
import Testing

@Test func legacyInstallAndOverridesStillWork() throws {
    let home = URL(filePath: "/home")
    let variables = CoreLocator.childEnvironment([:], home: home)
    #expect(variables["FREEFALL_ME"] == "/home/Library/Application Support/Freefall/me.yaml")
    #expect(variables["CHE_ME"] == variables["FREEFALL_ME"])
    let legacy = try CoreLocator.locateProduction(environment: [:], home: home) {
        $0.directory.path == "/home/Library/Application Support/che/runtime/che"
    }
    #expect(legacy.executable.path.hasSuffix("che/runtime/bin/python3"))
    let overrides = ["CHE_CORE_DIR": "/old", "CHE_CORE_PYTHON": "/python", "FREEFALL_CORE_DIR": "/new"]
    let checkout = try CoreLocator.locateProduction(environment: overrides, home: home) { $0.executable.path == "/python" }
    #expect(checkout.directory.path == "/new")
}

@Test func childEnvironmentStripsAmbientOptInsAndAliases() {
    let inherited = [
        "FREEFALL_LOOK": "1", "CHE_LOOK": "on",
        "FREEFALL_ROUTING": "latency", "CHE_ROUTING": " LATENCY ",
        "FREEFALL_LATENCY_ROUTING": "latency", "CHE_LATENCY_ROUTING": "1",
        "FREEFALL_LOOK_MODEL": "openrouter/other", "CHE_LOOK_MODEL": "openrouter/other",
        "FREEFALL_TRACE": "/private/tmp/trace", "CHE_TRACE": "/private/tmp/old-trace",
        "FREEFALL_LOG": "full", "CHE_LOG": "full",
        "FREEFALL_LESSONS": "on", "CHE_LESSONS": "1",
        "FREEFALL_SETTINGS": "/private/tmp/settings.json", "CHE_SETTINGS": "/private/tmp/old.json"
    ]

    let child = CoreLocator.childEnvironment(inherited, home: URL(filePath: "/home"))

    #expect(inherited.keys.allSatisfy { child[$0] == nil })
}

@Test func childEnvironmentKeepsExplicitOffsAndCliOverrides() {
    let inherited = [
        "FREEFALL_LOOK": "0", "CHE_LOOK": "off",
        "FREEFALL_ROUTING": "default", "CHE_ROUTING": "0",
        "FREEFALL_LATENCY_ROUTING": "false", "CHE_LATENCY_ROUTING": "no",
        "FREEFALL_CLOUD": "0", "CHE_CLOUD": "off",
        "FREEFALL_LOG": "0", "FREEFALL_LESSONS": "off",
        "FREEFALL_CORE_DIR": "/repo", "CHE_CORE_PYTHON": "/python",
        "CHE_SETUP_URL": "https://setup.example.test",
        "FREEFALL_ME": "/profiles/me.yaml", "KEEP_ME": "yes"
    ]

    let child = CoreLocator.childEnvironment(inherited, home: URL(filePath: "/home"))

    #expect(child["FREEFALL_LOOK"] == "0")
    #expect(child["CHE_LOOK"] == "off")
    #expect(child["FREEFALL_ROUTING"] == "default")
    #expect(child["CHE_ROUTING"] == "0")
    #expect(child["FREEFALL_LATENCY_ROUTING"] == "false")
    #expect(child["CHE_LATENCY_ROUTING"] == "no")
    #expect(child["FREEFALL_CLOUD"] == "0")
    #expect(child["CHE_CLOUD"] == "off")
    #expect(child["FREEFALL_LOG"] == "0")
    #expect(child["FREEFALL_LESSONS"] == "off")
    #expect(child["FREEFALL_CORE_DIR"] == "/repo")
    #expect(child["FREEFALL_CORE_PYTHON"] == "/python")
    #expect(child["FREEFALL_SETUP_URL"] == "https://setup.example.test")
    #expect(child["FREEFALL_ME"] == "/profiles/me.yaml")
    #expect(child["CHE_ME"] == "/profiles/me.yaml")
    #expect(child["KEEP_ME"] == "yes")
}

@Test func installationsTakePrecedenceOverCheckout() throws {
    let environment = ["FREEFALL_CORE_DIR": "/repo", "FREEFALL_CORE_PYTHON": "/env/python"]
    let home = URL(filePath: "/home")
    let current = try CoreLocator.locateProduction(environment: environment, home: home) { _ in true }
    #expect(current.executable.path == "/home/Library/Application Support/Freefall/runtime/bin/python3")
    let checkout = try CoreLocator.locateProduction(environment: environment, home: home) { $0.directory.path == "/repo" }
    #expect(checkout.executable.path == "/env/python")
    #expect(checkout.directory.path == "/repo")
    let installed = try CoreLocator.locateProduction(environment: environment, home: home) {
        !$0.executable.path.hasSuffix("python3")
    }
    #expect(installed.directory.path == "/home/Library/Application Support/Freefall/core")
    #expect(installed.executable.path == "/home/Library/Application Support/Freefall/runtime/venv/bin/python")
    #expect(throws: CoreLocator.LookupError.self) {
        try CoreLocator.locateProduction(environment: [:], home: home) { _ in false }
    }
}

@Test func productionLookupKeepsInstalledPrecedence() throws {
    let home = URL(filePath: "/home")
    let overrides = ["FREEFALL_CORE_DIR": "/repo", "FREEFALL_CORE_PYTHON": "/env/python"]

    let installed = try CoreLocator.locateProduction(environment: overrides, home: home) { _ in true }

    #expect(installed.executable.path == "/home/Library/Application Support/Freefall/runtime/bin/python3")
    #expect(installed.directory.path == "/home/Library/Application Support/Freefall/core")
}

@Test func productionLookupAcceptsLegacyEnvironmentAliases() throws {
    let home = URL(filePath: "/home")
    let aliases = ["CHE_CORE_DIR": "/old", "CHE_CORE_PYTHON": "/legacy/python"]

    let checkout = try CoreLocator.locateProduction(environment: aliases, home: home) {
        $0.directory.path == "/old"
    }

    #expect(checkout.executable.path == "/legacy/python")
    #expect(checkout.directory.path == "/old")
}

@Test func developmentLookupUsesTheExplicitCheckoutPaths() throws {
    let environment = ["FREEFALL_CORE_DIR": "/repo", "FREEFALL_CORE_PYTHON": "/env/python"]

    let launch = try CoreLocator.locateDevelopment(environment: environment) { _ in true }

    #expect(launch.executable.path == "/env/python")
    #expect(launch.directory.path == "/repo")
}

@Test func developmentLookupRejectsMissingEnvironmentVariables() {
    #expect(throws: CoreLocator.LookupError.self) {
        try CoreLocator.locateDevelopment(environment: [:]) { _ in true }
    }
    #expect(throws: CoreLocator.LookupError.self) {
        try CoreLocator.locateDevelopment(environment: ["FREEFALL_CORE_DIR": "/repo"]) { _ in true }
    }
    #expect(throws: CoreLocator.LookupError.self) {
        try CoreLocator.locateDevelopment(environment: ["FREEFALL_CORE_PYTHON": "/env/python"]) { _ in true }
    }
}

@Test func developmentLookupRejectsLegacyEnvironmentAliases() {
    let environment = ["CHE_CORE_DIR": "/old", "CHE_CORE_PYTHON": "/legacy/python"]

    #expect(throws: CoreLocator.LookupError.self) {
        try CoreLocator.locateDevelopment(environment: environment) { _ in true }
    }
}

@Test func developmentLookupRejectsRelativePaths() {
    #expect(throws: CoreLocator.LookupError.self) {
        try CoreLocator.locateDevelopment(
            environment: ["FREEFALL_CORE_DIR": "repo", "FREEFALL_CORE_PYTHON": "/env/python"]
        ) { _ in true }
    }
    #expect(throws: CoreLocator.LookupError.self) {
        try CoreLocator.locateDevelopment(
            environment: ["FREEFALL_CORE_DIR": "/repo", "FREEFALL_CORE_PYTHON": "env/python"]
        ) { _ in true }
    }
}

@Test func developmentLookupRejectsAnUnusableCheckoutWithoutFallback() {
    let environment = ["FREEFALL_CORE_DIR": "/repo", "FREEFALL_CORE_PYTHON": "/env/python"]

    #expect(throws: CoreLocator.LookupError.self) {
        try CoreLocator.locateDevelopment(environment: environment) { $0.directory.path != "/repo" }
    }
}

@Test func theCompileFlagSelectsTheLookupPolicy() throws {
    let home = URL(filePath: "/home")
    let environment = ["FREEFALL_CORE_DIR": "/repo", "FREEFALL_CORE_PYTHON": "/env/python"]

    let launch = try CoreLocator.locate(environment: environment, home: home) { _ in true }

#if FREEFALL_DEVELOPMENT
    #expect(launch.executable.path == "/env/python")
    #expect(launch.directory.path == "/repo")
#else
    #expect(launch.executable.path == "/home/Library/Application Support/Freefall/runtime/bin/python3")
    #expect(launch.directory.path == "/home/Library/Application Support/Freefall/core")
#endif
}

private func event(_ fields: String) throws -> CoreMessage {
    try #require(try CoreMessage.decode(line: Data("{\"v\":1,\(fields)}".utf8)))
}

private func readyLine() throws -> Data {
    let root = URL(filePath: #filePath).deletingLastPathComponent().appending(path: "../../../..")
    let bytes = try Data(contentsOf: root.appending(path: "protocol/fixtures/messages.json"))
    let groups = try #require(JSONSerialization.jsonObject(with: bytes) as? [String: [[String: Any]]])
    let ready = try #require(groups["core_to_client"]?.first { $0["type"] as? String == "ready" })
    return try JSONSerialization.data(withJSONObject: ready)
}

@Test(.timeLimit(.minutes(1))) func onlyPendingQuestionsCanBeAnsweredOnce() async throws {
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    await session.connect()
    var updates = await session.updates().makeAsyncIterator()
    #expect(await updates.next()?.isReady == false)
    let first = try #require(await pipe.sent.first)
    #expect(try ClientMessage.decode(line: first)?.type == "hello")

    pipe.receive(try readyLine())
    #expect(await updates.next()?.isReady == true)
    await session.start()
    pipe.receive(try encode(CoreMessage.state(.listening)))
    #expect(await updates.next()?.state == .listening)
    let request = #"{"v":1,"type":"confirm_request","id":"q","question":"Send?","risk":"send","timeout_s":30}"#
    pipe.receive(Data(request.utf8))
    #expect(await updates.next()?.pending?.id == "q")
    await session.answer(confirmation: "other", accept: true)
    await session.answer(confirmation: "q", accept: false)
    await session.answer(confirmation: "q", accept: true)
    #expect(await updates.next()?.pending == nil)
    let commands = try await pipe.sent.dropFirst().compactMap { try ClientMessage.decode(line: $0) }
    #expect(commands == [.start, .confirmReply(Reply(id: "q", accept: false))])

    await pipe.close()
    let end = await updates.next()
    #expect(end?.state == .stopped)
    #expect(end?.issue == .disconnected)
    #expect(await updates.next() == nil)
}

@Test func invalidOutputStopsTheSession() async {
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    await session.connect()
    pipe.receive(Data(#"{"v":1,"type":"state","value":"invalid"}"#.utf8))
    for await _ in await session.updates() {}
    #expect(await session.status.issue == .invalidRecord)
}

@Test(.timeLimit(.minutes(1))) func childPipesDiscardTheUnfinishedTail() async throws {
    let ready = try readyLine()
    let script = #"""
    IFS= read -r line || exit 1
    case "$line" in *hello*) printf '%s\n' "$1" ;; *) exit 2 ;; esac
    IFS= read -r -t 3 line || exit 3
    case "$line" in *start*) printf '%s\n' '{"v":1,"type":"state","value":"idle"}' ;; *) exit 4 ;; esac
    printf '%s' '{"v":1,"type":"state","value":"acting"}'
    """#
    let command = Launch(executable: URL(filePath: "/bin/sh"), directory: URL(filePath: "/"),
                         arguments: ["-c", script, "fake", String(decoding: ready, as: UTF8.self)])
    let pipe = try ProcessTransport(command, environment: [:])
    let session = CoreSession(transport: pipe)
    var updates = await session.updates().makeAsyncIterator()
    _ = await updates.next()
    await session.connect()
    #expect(await updates.next()?.isReady == true)
    await session.start()
    #expect(await updates.next()?.state == .idle)
    #expect(await updates.next()?.issue == .disconnected)
    #expect(await updates.next() == nil)
}

@Test func statusKeepsPrivateBackgroundLevelAndClearedHistory() throws {
    var status = CoreStatus()
    let now = ContinuousClock.now
    let state = #"{"v":1,"type":"state","value":"acting","private":true,"background":{"app":"Google Chrome"}}"#
    status.apply(try #require(try CoreMessage.decode(line: Data(state.utf8))), at: now)
    #expect(status.isPrivate && status.backgroundApp == "Google Chrome")

    status.apply(.level(Level(value: 0.42)), at: now)
    #expect(status.level == 0.42)
    #expect(status.levelUntil == now + .milliseconds(400))

    status.apply(.historyCleared(HistorySummary(entries: 7)), at: now)
    #expect(status.historyCleared?.entries == 7)

    status.apply(.state(.acting), at: now)
    #expect(!status.isPrivate && status.backgroundApp == nil)
}

@Test func anAccountsRecordRefreshesTheStoredVendorList() throws {
    var status = CoreStatus()
    status.apply(try #require(try CoreMessage.decode(line: try readyLine())))
    let refreshed = #"{"v":1,"type":"accounts","accounts":{"claude":true,"chatgpt":false,"key":true,"vendors":[{"name":"local","key_env":null,"local":true,"usable":true}]}}"#

    status.apply(try #require(try CoreMessage.decode(line: Data(refreshed.utf8))))

    #expect(status.capabilities?.accounts.vendors.map(\.name) == ["local"])
    #expect(status.capabilities?.accounts.key == true)
}

@Test func historyClearedDropsTheLastRequestAndKeepsTheSession() throws {
    let now = ContinuousClock.now
    var status = CoreStatus()
    status.apply(try #require(try CoreMessage.decode(line: try readyLine())), at: now)
    status.apply(try event(#""type":"state","value":"listening""#), at: now)
    status.apply(.level(Level(value: 0.42)), at: now)
    status.apply(try event(#""type":"transcript","text":"open Notes","lang":"en","final":true"#), at: now)
    status.apply(try event(#""type":"state","value":"acting""#), at: now)
    status.apply(try event(#""type":"action","line":"open_app","status":"done""#), at: now)
    status.apply(try event(#""type":"answer","text":"Opened Notes","lang":"en""#), at: now)
    status.apply(try event(#""type":"error","message":"Missed","fatal":false"#), at: now)
    status.apply(.state(.idle), at: now + .milliseconds(400))
    status.apply(try event(#""type":"looked","app":"Notes","surface":false"#), at: now + .milliseconds(500))
    status.apply(try event(#""type":"confirm_request","id":"q","question":"Send?","risk":"send","timeout_s":30"#),
                 at: now + .milliseconds(600))
    #expect(status.elapsed == .milliseconds(400) && status.completedUntil != nil)
    #expect(status.transcript != nil && status.action != nil && status.answer != nil && status.steps.count == 1)
    #expect(status.looked != nil && status.error != nil && status.errorUntil != nil)
    #expect(status.pending?.id == "q" && status.deadline != nil)

    status.apply(.historyCleared(HistorySummary(entries: 3)), at: now + .seconds(1))

    #expect(status.historyCleared?.entries == 3)
    #expect(status.transcript == nil && status.action == nil && status.actionUntil == nil)
    #expect(status.steps.isEmpty && status.answer == nil && status.elapsed == nil)
    #expect(status.completedUntil == nil && status.error == nil && status.errorUntil == nil)
    #expect(status.looked == nil)
    #expect(status.isReady && status.state == .idle && status.settings != nil)
    #expect(status.level == 0.42 && status.levelUntil == now + .milliseconds(400))
    #expect(status.pending?.id == "q" && status.deadline != nil)
}

@Test(.timeLimit(.minutes(1))) func clearHistoryClearsTheLastRequestOnlyAfterTheAcknowledgment() async throws {
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    await session.connect()
    var updates = await session.updates().makeAsyncIterator()
    _ = await updates.next()
    pipe.receive(try readyLine())
    #expect(await updates.next()?.isReady == true)
    pipe.receive(Data(#"{"v":1,"type":"state","value":"idle"}"#.utf8))
    #expect(await updates.next()?.state == .idle)
    pipe.receive(Data(#"{"v":1,"type":"level","value":0.42}"#.utf8))
    #expect(await updates.next()?.level == 0.42)
    pipe.receive(Data(#"{"v":1,"type":"transcript","text":"open Notes","lang":"en","final":true}"#.utf8))
    #expect(await updates.next()?.transcript?.text == "open Notes")

    await session.clearHistory()
    let waiting = await session.status
    let commands = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(waiting.transcript?.text == "open Notes")
    #expect(commands.last == .historyClear)

    pipe.receive(Data(#"{"v":1,"type":"history_cleared","entries":2}"#.utf8))
    let cleared = try #require(await updates.next())
    #expect(cleared.historyCleared?.entries == 2)
    #expect(cleared.transcript == nil && cleared.action == nil && cleared.answer == nil)
    #expect(cleared.steps.isEmpty && cleared.elapsed == nil)
    #expect(cleared.isReady && cleared.state == .idle && cleared.level == 0.42)
    await session.say("again")
    let sent = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(sent.last == .say(Say("again")))
    await pipe.close()
    _ = await updates.next()
}

@Test func theNewCommandsReachTheChild() async throws {
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    await session.connect()
    await session.addPrivate(PrivacyEntry(kind: .site, value: "example.com"))
    await session.removePrivate(PrivacyEntry(kind: .app, value: "com.example.app"))
    await session.clearHistory()
    await session.reloadProfile()
    let commands = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }

    #expect(commands == [.hello(Hello(client: "freefall-macos", version: "0.2.0")),
                         .privacyAdd(PrivacyEntry(kind: .site, value: "example.com")),
                         .privacyRemove(PrivacyEntry(kind: .app, value: "com.example.app")),
                         .historyClear, .profileReload])
}

@Test func aReleaseRunsItsInterpreterOnTheCodeBesideIt() throws {
    let home = URL(filePath: "/home")
    let release = try CoreLocator.locateProduction(environment: [:], home: home) { _ in true }
    #expect(release.executable.path == "/home/Library/Application Support/Freefall/runtime/bin/python3")
    #expect(release.directory.path == "/home/Library/Application Support/Freefall/core")
}

@Test func aProfileLeftByAnEarlierInstallIsUsedWhileItIsTheOnlyOne() throws {
    let home = FileManager.default.temporaryDirectory.appending(path: "freefall-profile-\(UUID().uuidString)")
    defer { try? FileManager.default.removeItem(at: home) }
    let earlier = home.appending(path: "Library/Application Support/che")
    try FileManager.default.createDirectory(at: earlier, withIntermediateDirectories: true)
    try "name: Ana".write(to: earlier.appending(path: "me.yaml"), atomically: true, encoding: .utf8)
    #expect(CoreLocator.profile(home).path.hasSuffix("che/me.yaml"))
    #expect(CoreLocator.childEnvironment([:], home: home)["FREEFALL_ME"]?.hasSuffix("che/me.yaml") == true)

    let current = home.appending(path: "Library/Application Support/Freefall")
    try FileManager.default.createDirectory(at: current, withIntermediateDirectories: true)
    try "name: Ana".write(to: current.appending(path: "me.yaml"), atomically: true, encoding: .utf8)
    #expect(CoreLocator.profile(home).path.hasSuffix("Freefall/me.yaml"))
}
