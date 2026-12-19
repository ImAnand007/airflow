import Foundation

public enum Phase: Equatable, Sendable {
    case waiting, downloading(Int64, Int64), verifying, unpacking, done, failed(SetupIssue)
}

public struct Transfer: Sendable {
    public let item: Manifest.Item
    public internal(set) var phase: Phase = .waiting
    public internal(set) var bytes: Int64 = 0
}

struct Rate {
    private var previous: (bytes: Int64, time: TimeInterval)?
    private(set) var bytesPerSecond = 0.0
    private let sampleInterval = 0.25
    private let weight = 0.25

    mutating func record(_ bytes: Int64, at now: TimeInterval) {
        guard let previous, bytes >= previous.bytes else {
            self.previous = (bytes, now)
            return
        }
        let elapsed = now - previous.time
        guard elapsed >= sampleInterval else { return }
        let current = Double(bytes - previous.bytes) / elapsed
        bytesPerSecond = bytesPerSecond == 0 ? current : weight * current + (1 - weight) * bytesPerSecond
        self.previous = (bytes, now)
    }

    func remaining(_ bytes: Int64) -> TimeInterval? {
        bytesPerSecond > 0 ? Double(bytes) / bytesPerSecond : nil
    }
}
