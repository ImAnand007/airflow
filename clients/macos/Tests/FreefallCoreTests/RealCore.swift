import FreefallCore
import FreefallProtocol
import Foundation
import Testing

/// The checkout of the core this test may start, from the environment; nil skips the test.
private func checkout() -> Launch? {
    let environment = ProcessInfo.processInfo.environment
    guard let directory = environment["FREEFALL_CORE_DIR"], let python = environment["FREEFALL_CORE_PYTHON"] else {
        return nil
    }
    return Launch(executable: URL(filePath: python), directory: URL(filePath: directory))
}

/// The two halves meet: this client starts the real core and they greet each other over real
/// pipes. It only runs when `FREEFALL_CORE_DIR` and `FREEFALL_CORE_PYTHON` name a checkout, loads no model
/// and opens nothing on screen (the core answers `hello` before it builds anything).
@Test(.enabled(if: checkout() != nil), .timeLimit(.minutes(1)))
func theRealCoreAnswersHelloAndQuits() async throws {
    let launch = try #require(checkout())
    let transport = try ProcessTransport(launch, environment: ProcessInfo.processInfo.environment)
    let session = CoreSession(transport: transport)
    var updates = await session.updates().makeAsyncIterator()
    _ = await updates.next()
    await session.connect()
    let ready = try #require(await updates.next())
    #expect(ready.isReady)
    #expect(ready.issue == nil)
    await session.quit()
    var last = ready
    while let next = await updates.next() { last = next }
    #expect(last.state == .stopped)
}
