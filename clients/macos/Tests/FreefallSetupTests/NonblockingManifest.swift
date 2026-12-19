@testable import FreefallSetup
import Darwin
import Foundation
import Testing

private struct NonblockingFixture {
    let root: URL
    var folder: URL { root.appending(path: "Payload") }
    var manifest: URL { folder.appending(path: "manifest.json") }

    init() throws {
        root = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    }

    func remove() {
        try? FileManager.default.removeItem(at: root)
    }
}

private enum ManifestObservation: Sendable {
    case loaded(Manifest)
    case rejected(SetupIssue)
    case failed
    case timedOut
}

private final class ManifestAttempt: @unchecked Sendable {
    private static let openAttempts = 200
    private static let retryDelayInMicroseconds: UInt32 = 10_000
    private static let timeoutInSeconds: TimeInterval = 2

    private let lock = NSLock()
    private let manifestPath: String
    private var continuation: CheckedContinuation<ManifestObservation, Never>?
    private var pendingObservation: ManifestObservation?
    private var isCompleted = false

    init(manifestPath: String) {
        self.manifestPath = manifestPath
    }

    func wait() async -> ManifestObservation {
        let timer = DispatchWorkItem { [self] in timeOut() }
        DispatchQueue.global().asyncAfter(deadline: .now() + Self.timeoutInSeconds, execute: timer)
        defer { timer.cancel() }

        return await withCheckedContinuation { continuation in
            lock.lock()
            if let pendingObservation {
                lock.unlock()
                continuation.resume(returning: pendingObservation)
                return
            }
            self.continuation = continuation
            lock.unlock()
        }
    }

    func record(_ observation: ManifestObservation) {
        lock.lock()
        guard !isCompleted else {
            lock.unlock()
            return
        }
        isCompleted = true
        let waiting = continuation
        continuation = nil
        if waiting == nil { pendingObservation = observation }
        lock.unlock()

        waiting?.resume(returning: observation)
    }

    private func timeOut() {
        lock.lock()
        guard !isCompleted else {
            lock.unlock()
            return
        }
        isCompleted = true
        let waiting = continuation
        continuation = nil
        if waiting == nil { pendingObservation = .timedOut }
        lock.unlock()

        releaseBlockedReader()
        waiting?.resume(returning: .timedOut)
    }

    private func releaseBlockedReader() {
        for _ in 0..<Self.openAttempts {
            let descriptor = open(manifestPath, O_WRONLY | O_NONBLOCK)
            if descriptor >= 0 {
                _ = close(descriptor)
                return
            }
            guard errno == ENXIO else { return }
            usleep(Self.retryDelayInMicroseconds)
        }
    }
}

@Test func manifestRejectsFIFOWithoutBlocking() async throws {
    let fixture = try NonblockingFixture()
    defer { fixture.remove() }
    try #require(mkfifo(fixture.manifest.path, 0o600) == 0)

    let reader = PayloadReader(folder: fixture.folder, release: "1.0.0")
    let attempt = ManifestAttempt(manifestPath: fixture.manifest.path)
    _ = Task.detached {
        do {
            attempt.record(.loaded(try await reader.manifest()))
        } catch {
            attempt.record((error as? SetupIssue).map(ManifestObservation.rejected) ?? .failed)
        }
    }

    let observation = await attempt.wait()

    switch observation {
    case .rejected(let issue):
        #expect(issue == .manifest)

    case .timedOut:
        Issue.record("manifest blocked on FIFO")

    default:
        Issue.record("Expected manifest to reject the FIFO")
    }
}
