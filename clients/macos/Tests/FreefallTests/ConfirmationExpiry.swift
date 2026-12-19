import Foundation
import FreefallCore
import FreefallProtocol
import Testing

private func confirmationRequest(_ id: String, timeoutSeconds: UInt32 = 30) -> Data {
    let record = #"{"v":1,"type":"confirm_request","id":"\#(id)","question":"Send?","#
        + #""risk":"send","timeout_s":\#(timeoutSeconds)}"#
    return Data(record.utf8)
}

private func confirmationClosed(_ id: String) -> Data {
    let record = #"{"v":1,"type":"confirm_closed","id":"\#(id)","reason":"cancelled"}"#
    return Data(record.utf8)
}

private func send(_ command: ClientMessage, on session: CoreSession) async {
    switch command {
    case .stop: await session.stop()
    case .cancel: await session.cancel()
    case .quit: await session.quit()
    default: Issue.record("Unexpected session command")
    }
}

private actor BlockingTransport: CoreTransport {
    nonisolated let lines: AsyncStream<Result<Data, ProtocolError>>
    private nonisolated let channel: AsyncStream<Result<Data, ProtocolError>>.Continuation
    private var isBlockingNextSend = false
    private var sendStarted: CheckedContinuation<Void, Never>?
    private var sendRelease: CheckedContinuation<Void, Never>?
    private(set) var sent: [Data] = []

    init() {
        let channel = AsyncStream<Result<Data, ProtocolError>>.makeStream()
        lines = channel.stream
        self.channel = channel.continuation
    }

    nonisolated func receive(_ line: Data) {
        channel.yield(.success(line))
    }

    func blockNextSend() {
        isBlockingNextSend = true
    }

    func waitUntilSendStarts() async {
        guard sendRelease == nil else { return }
        await withCheckedContinuation { continuation in
            sendStarted = continuation
        }
    }

    func releaseSend() {
        sendRelease?.resume()
        sendRelease = nil
    }

    func close() {
        channel.finish()
    }

    func send(_ line: Data) async throws {
        sent.append(line)
        guard isBlockingNextSend else { return }

        isBlockingNextSend = false
        await withCheckedContinuation { continuation in
            sendRelease = continuation
            sendStarted?.resume()
            sendStarted = nil
        }
    }
}

private func connectedSession(_ transport: MemoryTransport) async -> CoreSession {
    let session = CoreSession(transport: transport)
    await session.connect()
    return session
}

@Test func stoppingStatusDismissesConfirmationAndDeadline() throws {
    var status = CoreStatus()
    let now = ContinuousClock.now
    status.apply(try #require(try CoreMessage.decode(line: confirmationRequest("q"))), at: now)

    #expect(status.pending?.id == "q")
    #expect(status.deadline == now + .seconds(30))

    status.apply(.state(.stopped), at: now)

    #expect(status.pending == nil)
    #expect(status.deadline == nil)
}

@Test(arguments: [ClientMessage.stop, .cancel, .quit])
func stoppingCancellingOrQuittingDismissesConfirmationBeforeSendSuspends(_ command: ClientMessage) async throws {
    let transport = BlockingTransport()
    let session = CoreSession(transport: transport)
    await session.connect()
    var updates = await session.updates().makeAsyncIterator()
    _ = await updates.next()
    transport.receive(confirmationRequest("q"))
    #expect(await updates.next()?.pending?.id == "q")

    await transport.blockNextSend()
    let sending = Task { await send(command, on: session) }
    await transport.waitUntilSendStarts()

    #expect(await session.status.pending == nil)
    #expect(await session.status.deadline == nil)
    #expect(await updates.next()?.pending == nil)

    await transport.releaseSend()
    await sending.value
    let commands = try await transport.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(commands == [.hello(Hello(client: "freefall-macos", version: "0.2.0")), command])
    await transport.close()
}

@Test(.timeLimit(.minutes(1)))
func expiredAnswerClearsConfirmationLocallyWithoutSending() async throws {
    let pipe = MemoryTransport()
    let session = await connectedSession(pipe)
    var updates = await session.updates().makeAsyncIterator()
    _ = await updates.next()
    pipe.receive(confirmationRequest("q", timeoutSeconds: 0))
    #expect(await updates.next()?.pending?.id == "q")

    await session.answer(confirmation: "q", accept: true)

    let cleared = await updates.next()
    #expect(cleared?.pending == nil)
    #expect(cleared?.deadline == nil)
    let commands = try await pipe.sent.dropFirst().compactMap { try ClientMessage.decode(line: $0) }
    #expect(commands.isEmpty)
    await pipe.close()
}

@Test(.timeLimit(.minutes(1)))
func staleAnswerDoesNotAffectANewerConfirmation() async throws {
    let pipe = MemoryTransport()
    let session = await connectedSession(pipe)
    var updates = await session.updates().makeAsyncIterator()
    _ = await updates.next()
    pipe.receive(confirmationRequest("old"))
    #expect(await updates.next()?.pending?.id == "old")
    pipe.receive(confirmationClosed("old"))
    #expect(await updates.next()?.pending == nil)
    pipe.receive(confirmationRequest("new"))
    #expect(await updates.next()?.pending?.id == "new")

    await session.answer(confirmation: "old", accept: true)

    #expect(await session.status.pending?.id == "new")
    #expect(await session.status.deadline != nil)
    let commands = try await pipe.sent.dropFirst().compactMap { try ClientMessage.decode(line: $0) }
    #expect(commands.isEmpty)
    await pipe.close()
}
