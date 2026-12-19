import FreefallProtocol
import Foundation

/// Serializes commands and publishes complete snapshots for each observer.
public actor CoreSession {
    /// Most recent snapshot.
    public private(set) var status = CoreStatus()
    private let transport: any CoreTransport
    private var observers: [UUID: AsyncStream<CoreStatus>.Continuation] = [:]
    private var connected = false
    private var ended = false
    private var expiry: Task<Void, Never>?

    /// Takes ownership of one transport.
    public init(transport: any CoreTransport) { self.transport = transport }

    /// Sends hello once and begins processing incoming lines.
    public func connect() async {
        guard !connected, !ended else { return }
        connected = true
        await send(.hello(Hello(client: "freefall-macos", version: "0.2.0")))
        Task { await listen() }
    }

    /// Replays the latest snapshot before streaming changes.
    public func updates() -> AsyncStream<CoreStatus> {
        let id = UUID()
        let channel = AsyncStream<CoreStatus>.makeStream()
        channel.continuation.yield(status)
        if ended {
            channel.continuation.finish()
            return channel.stream
        }
        observers[id] = channel.continuation
        channel.continuation.onTermination = { [weak self] _ in
            Task { await self?.remove(id) }
        }
        return channel.stream
    }

    /// Begin listening.
    public func start() async { await send(.start) }
    /// Stop listening and executing.
    public func stop() async { await send(.stop) }
    /// Interrupt the current command.
    public func cancel() async { await send(.cancel) }
    /// Submit typed text.
    public func say(_ text: String) async { await send(.say(Say(text))) }
    /// Request a settings update.
    public func set(_ changes: Changes) async { await send(.settingsSet(changes)) }
    /// Keep one app or site off the cloud.
    public func addPrivate(_ entry: PrivacyEntry) async { await send(.privacyAdd(entry)) }
    /// Drop one of the person's own entries.
    public func removePrivate(_ entry: PrivacyEntry) async { await send(.privacyRemove(entry)) }
    /// Forget what was learnt from past requests.
    public func clearHistory() async { await send(.historyClear) }
    /// Read the person's data file again.
    public func reloadProfile() async { await send(.profileReload) }
    /// Refresh privacy access.
    public func checkPermissions() async { await send(.permissionsCheck) }
    /// Request graceful exit.
    public func quit() async { await send(.quit) }

    /// Consumes only the current, unexpired request before suspending.
    public func answer(confirmation id: String, accept: Bool) async {
        guard status.pending?.id == id, let deadline = status.deadline, deadline > .now else { return }
        status.dismiss()
        publish()
        await send(.confirmReply(Reply(id: id, accept: accept)))
    }

    /// Clears the visible answer once the person dismisses it.
    package func dismissAnswer(id: UInt64) {
        if status.dismissAnswer(id: id) { publish() }
    }

    private func listen() async {
        do {
            for await line in transport.lines {
                guard !ended else { return }
                guard let event = try CoreMessage.decode(line: line.get()) else { continue }
                status.apply(event)
                if case .confirmRequest = event { scheduleExpiry() }
                if event == .bye || status.error?.fatal == true {
                    await finish(nil)
                    return
                }
                publish()
            }
            await finish(.disconnected)
        } catch {
            await finish(.invalidRecord)
        }
    }

    private func scheduleExpiry() {
        expiry?.cancel()
        guard let deadline = status.deadline else { return }
        expiry = Task {
            do { try await Task.sleep(until: deadline, clock: .continuous) } catch { return }
            guard status.deadline == deadline else { return }
            status.dismiss()
            publish()
        }
    }

    private func send(_ command: ClientMessage) async {
        guard !ended else { return }
        do {
            try await transport.send(encode(command))
        } catch is ProtocolError {
            await finish(.invalidRecord)
        } catch {
            await finish(.disconnected)
        }
    }

    private func remove(_ id: UUID) { observers[id] = nil }

    private func publish() {
        for observer in observers.values { observer.yield(status) }
    }

    private func finish(_ issue: SessionIssue?) async {
        guard !ended else { return }
        ended = true
        expiry?.cancel()
        status.finish(issue)
        publish()
        for observer in observers.values { observer.finish() }
        observers.removeAll()
        await transport.close()
    }
}
