import Foundation
import Observation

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
    public var secondsLeft: TimeInterval? { paused ? nil : rate.remaining(total - bytesDone) }

    private let installer: Installer
    private let configuration: URLSessionConfiguration
    private var task: Task<Void, Never>?
    private var extras: Set<String>?
    private var selected: [Transfer] { transfers.filter { includes($0.item) } }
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
        installer = Installer(root: root)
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
            guard case .folder(let folder) = source else { throw SetupIssue.manifest }
            let fetcher = Fetcher(folder: folder, configuration: configuration)
            try await prepare(fetcher)
            try await install(required: true, using: fetcher)
            try await install(required: false, using: fetcher)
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

    private func prepare(_ fetcher: Fetcher) async throws {
        if transfers.isEmpty {
            let items = try await fetcher.manifest().items
            let ordered = items.filter(\.required) + items.filter { !$0.required }
            transfers = ordered.map { Transfer(item: $0) }
        }
        let recorded = try installer.installed()
        extras?.formUnion(recorded.keys)
        current = nil
        for index in transfers.indices {
            let item = transfers[index].item
            let done = try installer.contains(item, recorded: recorded)
            let bytes = done ? item.bytes : try item.bytes - installer.remaining(item)
            transfers[index] = Transfer(item: item, phase: done ? .done : .waiting, bytes: bytes)
        }
        changed?()
    }

    private func install(required: Bool, using fetcher: Fetcher) async throws {
        let pending = transfers.indices.filter {
            let transfer = transfers[$0]
            return transfer.item.required == required && includes(transfer.item) && transfer.phase != .done
        }
        guard let first = pending.first else { return }
        current = first
        let needed = pending.reduce(Int64.zero) { $0 + (transfers[$1].item.bytes - transfers[$1].bytes) }
        let missing = needed - (try capacity(installer.root))
        if missing > 0 { throw SetupIssue.space(missing) }

        for index in pending {
            try Task.checkCancellation()
            current = index
            try await download(index, using: fetcher)
        }
    }

    private func download(_ index: Int, using fetcher: Fetcher) async throws {
        let item = transfers[index].item
        let cache = installer.cache(item)
        if FileManager.default.fileExists(atPath: cache.path) { try FileManager.default.removeItem(at: cache) }
        try await fetcher.fetch(item, to: cache) { phase in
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
