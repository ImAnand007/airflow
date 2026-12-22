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
    private var expiryGeneration: UInt64 = 0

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
        snapshots(buffering: .unbounded)
    }

    /// Keep only the newest complete snapshot when drawing falls behind the core.
    package func displayUpdates() -> AsyncStream<CoreStatus> {
        snapshots(buffering: .bufferingNewest(1))
    }

    private func snapshots(
        buffering policy: AsyncStream<CoreStatus>.Continuation.BufferingPolicy
    ) -> AsyncStream<CoreStatus> {
        let id = UUID()
        let channel = AsyncStream<CoreStatus>.makeStream(bufferingPolicy: policy)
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
    public func stop() async {
        dismissPending()
        await send(.stop)
    }
    /// Interrupt the current command.
    public func cancel() async {
        dismissPending()
        await send(.cancel)
    }
    /// Submit typed text.
    public func say(_ text: String) async { await send(.say(Say(text))) }
    /// Request a settings update.
    public func set(_ changes: Changes) async { await send(.settingsSet(changes)) }
    /// Store one vendor's API key in the core.
    public func setKey(vendor: String, value: String) async {
        await send(.keySet(KeySet(vendor: vendor, value: value)))
    }
    /// Ask the core for one vendor's model ids.
    @discardableResult
    public func listModels(vendor: String) async -> Bool {
        guard !ended else { return false }

        await send(.modelsList(ModelsList(vendor: vendor)))
        return true
    }
    /// Forget what was learnt from past requests.
    @discardableResult
    public func clearHistory() async -> Bool {
        guard !ended, status.historyClear != .clearing else { return false }

        status.beginHistoryClear()
        await send(.historyClear)
        return true
    }
    /// Ask what was learned in each app.
    public func listLearned() async { await send(.learnedList) }
    /// Write what was learned to a file, or add what a file shares.
    public func shareLearned(_ direction: LearnedSharing.Direction, path: String) async {
        guard !ended, !status.learnedSharing.isRunning else { return }

        let file = SharedFile(path: path)
        status.beginLearnedSharing(direction)
        await send(direction == .exporting ? .learnedExport(file) : .learnedImport(file))
    }
    /// Read the person's data file again.
    public func reloadProfile() async { await send(.profileReload) }
    /// Refresh privacy access.
    public func checkPermissions() async { await send(.permissionsCheck) }
    /// Request graceful exit.
    public func quit() async {
        dismissPending()
        await send(.quit)
    }

    /// Clears the matching request and replies only before its deadline.
    public func answer(confirmation id: String, accept: Bool) async {
        guard status.pending?.id == id else { return }

        let deadline = status.deadline
        dismissPending()
        guard let deadline, deadline > .now else { return }

        await send(.confirmReply(Reply(id: id, accept: accept)))
    }

    /// Clears the visible answer once the person dismisses it.
    package func dismissAnswer(id: UInt64) {
        if status.dismissAnswer(id: id) { publish() }
    }

    /// Clears the visible notice once the person dismisses it.
    package func dismissWarning() {
        if status.dismissWarning() { publish() }
    }

    private func listen() async {
        do {
            for await line in transport.lines {
                guard !ended else { return }
                guard let event = try CoreMessage.decode(line: line.get()) else { continue }
                status.apply(event)
                if case .confirmRequest = event {
                    scheduleExpiry()
                } else if status.pending == nil {
                    cancelExpiry()
                }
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
        cancelExpiry()
        guard let pending = status.pending, let deadline = status.deadline else { return }

        let generation = expiryGeneration
        expiry = Task {
            do { try await Task.sleep(until: deadline, clock: .continuous) } catch { return }
            guard expiryGeneration == generation,
                  status.pending?.id == pending.id,
                  status.deadline == deadline else { return }
            dismissPending()
        }
    }

    private func cancelExpiry() {
        expiry?.cancel()
        expiry = nil
        expiryGeneration += 1
    }

    private func dismissPending() {
        let hadPending = status.pending != nil || status.deadline != nil
        cancelExpiry()
        status.dismiss()
        if hadPending {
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
        cancelExpiry()
        status.finish(issue)
        publish()
        for observer in observers.values { observer.finish() }
        observers.removeAll()
        await transport.close()
    }
}
