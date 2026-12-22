import Foundation
import Observation

protocol SetupSource: Sendable {
    func manifest() async throws -> Manifest
    func fetch(_ item: Manifest.Item, to destination: URL, progress: @Sendable (Phase) async -> Void) async throws
    func unpackedSizes() async throws -> [String: Int64]?
}

extension SetupSource {
    func unpackedSizes() async throws -> [String: Int64]? { nil }
}

extension Fetcher: SetupSource {}

@Observable @MainActor public final class Setup {
    public let source: Source
    public private(set) var transfers: [Transfer] = []
    public private(set) var failure: SetupIssue?
    public private(set) var paused = false
    public private(set) var current: Int?
    public var changed: (() -> Void)?
    public var requiredDone: Bool {
        source == .development || (!transfers.isEmpty && transfers.allSatisfy { !$0.item.required || $0.phase == .done })
    }
    public var allDone: Bool { requiredDone && selected.allSatisfy { $0.phase == .done } }
    public var bytesDone: Int64 { selected.reduce(0) { $0 + $1.bytes } }
    public var total: Int64 { selected.reduce(0) { $0 + $1.item.bytes } }
    public var bytesPerSecond: Double { rate.bytesPerSecond }
    public var secondsLeft: TimeInterval? { paused || failure != nil ? nil : rate.remaining(total - bytesDone) }

    private let installer: Installer
    private let configuration: URLSessionConfiguration
    private var task: Task<Void, Never>?
    private var extras: Set<String>?
    private var selected: [Transfer] { transfers.filter { includes($0.item) } }
    private var payloadSizes: [String: Int64] = [:]
    private var rate = Rate()
    private var lastUpdate = ContinuousClock.now
    var capacity: (URL) throws -> Int64 = { root in
        let space = try root.resourceValues(forKeys: [.volumeAvailableCapacityForImportantUsageKey])
        guard let available = space.volumeAvailableCapacityForImportantUsage else { throw SetupIssue.storage }
        return available
    }

    /// Own downloads independently of the lifetime of a window.
    public init(source: Source, root: URL, configuration: URLSessionConfiguration = .ephemeral) {
        self.source = source
        if case .payload(_, _) = source {
            installer = Installer(root: root, validatesLayout: true)
        } else {
            installer = Installer(root: root)
        }
        self.configuration = configuration
    }

    /// Begin one run, returning its lifetime for headless clients.
    @discardableResult public func start() -> Task<Void, Never>? {
        guard !allDone, !paused, task == nil else { return task }
        failure = nil
        rate = Rate()
        task = Task { await run() }
        changed?()
        return task
    }

    /// Keep partial files for the next range request.
    public func pause() {
        guard !allDone, failure == nil else { return }
        paused = true
        task?.cancel()
        changed?()
    }

    /// Wait for the cancelled writer to release its file before restarting.
    @discardableResult public func resume() -> Task<Void, Never>? {
        guard paused else { return task }
        paused = false
        let previous = task
        task = Task {
            await previous?.value
            await run()
        }
        rate = Rate()
        changed?()
        return task
    }

    /// Retry the interrupted release without duplicating completed work.
    public func retry() {
        guard failure != nil else { return }
        start()
    }

    /// Reconcile a fresh release with the installed digests after the current run finishes.
    public func checkForUpdates() {
        guard case .folder = source, allDone, task == nil else { return }
        transfers.removeAll()
        start()
    }

    /// Leave optional payloads in the manifest until the person chooses one.
    package func chooseExtrasIndividually() {
        guard task == nil, transfers.isEmpty else { return }
        extras = []
    }

    /// Add one known model to the verified installation queue.
    @discardableResult package func downloadExtra(_ id: String) -> Task<Void, Never>? {
        guard allDone, task == nil, let extra = transfers.first(where: { $0.item.id == id }),
              !extra.item.required, extra.phase == .waiting else { return nil }
        extras?.insert(id)
        return start()
    }

    private func includes(_ item: Manifest.Item) -> Bool {
        item.required || (extras?.contains(item.id) ?? true)
    }

    private func run() async {
        do {
            try Task.checkCancellation()
            let origin = try setupSource()
            try await prepare(origin)
            try await install(required: true, using: origin)
            try await install(required: false, using: origin)
            current = nil
        } catch {
            guard !Task.isCancelled else { return }
            let issue = Self.issue(error)
            failure = issue
            if let current { transfers[current].phase = .failed(issue) }
        }
        guard !Task.isCancelled else { return }
        task = nil
        changed?()
    }

    private func setupSource() throws -> any SetupSource {
        switch source {
        case .folder(let folder):
            return Fetcher(folder: folder, configuration: configuration)
        case .payload(let folder, let release):
            return PayloadReader(folder: folder, release: release)
        default:
            throw SetupIssue.manifest
        }
    }

    private var hasBundledPayload: Bool {
        if case .payload = source { return true }
        return false
    }

    private func prepare(_ origin: any SetupSource) async throws {
        if transfers.isEmpty {
            let items = try await origin.manifest().items
            let ordered = items.filter(\.required) + items.filter { !$0.required }
            transfers = ordered.map { Transfer(item: $0) }
        }
        payloadSizes = hasBundledPayload ? try await origin.unpackedSizes() ?? [:] : [:]
        let recorded = try installer.installed()
        try await installer.removeLeftovers(keeping: transfers.map(\.item))
        extras?.formUnion(recorded.keys)
        current = nil
        for index in transfers.indices {
            let item = transfers[index].item
            let done = try installer.contains(item, recorded: recorded)
            let bytes = try completedBytes(item, isDone: done)
            transfers[index] = Transfer(item: item, phase: done ? .done : .waiting, bytes: bytes)
        }
        changed?()
    }

    private func completedBytes(_ item: Manifest.Item, isDone: Bool) throws -> Int64 {
        if isDone { return item.bytes }
        if hasBundledPayload { return 0 }
        return try item.bytes - installer.remaining(item)
    }

    private func install(required: Bool, using origin: any SetupSource) async throws {
        let pending = transfers.indices.filter {
            let transfer = transfers[$0]
            return transfer.item.required == required && includes(transfer.item) && transfer.phase != .done
        }
        guard let first = pending.first else { return }
        current = first
        let needed = pending.reduce(Int64.zero) { total, index in
            addingClamped(total, preflightBytes(transfers[index]))
        }
        let missing = spaceShortfall(needed, capacity: try capacity(installer.root))
        if missing > 0 { throw SetupIssue.space(missing) }

        for index in pending {
            try Task.checkCancellation()
            current = index
            try await download(index, using: origin)
        }
    }

    private func remainingBytes(_ transfer: Transfer) -> Int64 {
        if hasBundledPayload { return transfer.item.bytes }
        return transfer.item.bytes - transfer.bytes
    }

    private func preflightBytes(_ transfer: Transfer) -> Int64 {
        let compressed = remainingBytes(transfer)
        guard hasBundledPayload, let uncompressed = payloadSizes[transfer.item.unpackTo] else {
            return compressed
        }

        return addingClamped(compressed, uncompressed)
    }

    private func addingClamped(_ first: Int64, _ second: Int64) -> Int64 {
        let (sum, overflow) = first.addingReportingOverflow(second)
        return overflow ? Int64.max : sum
    }

    private func spaceShortfall(_ needed: Int64, capacity: Int64) -> Int64 {
        guard needed > capacity else { return 0 }
        let (difference, overflow) = needed.subtractingReportingOverflow(capacity)
        return overflow ? Int64.max : difference
    }

    private func download(_ index: Int, using origin: any SetupSource) async throws {
        let item = transfers[index].item
        let cache = installer.cache(item)
        if FileManager.default.fileExists(atPath: cache.path) { try FileManager.default.removeItem(at: cache) }
        try await origin.fetch(item, to: cache) { phase in
            await self.update(index, phase: phase)
        }
        try Task.checkCancellation()
        if item.kind == .archive { update(index, phase: .unpacking) }
        try await installer.install(item)
        update(index, phase: .done)
    }

    private func update(_ index: Int, phase: Phase) {
        if case .downloading(let bytes, let total) = phase {
            if bytes > 0 && bytes < total && lastUpdate.duration(to: .now) < .milliseconds(100) { return }
            lastUpdate = .now
            transfers[index].bytes = bytes
            rate.record(bytesDone, at: ProcessInfo.processInfo.systemUptime)
        }
        transfers[index].phase = phase
        changed?()
    }

    private static func issue(_ error: Error) -> SetupIssue {
        switch error {
        case let issue as SetupIssue: issue
        case let error as URLError: error.code == .notConnectedToInternet ? .offline : .network
        case is DecodingError: .manifest
        default: .storage
        }
    }
}
