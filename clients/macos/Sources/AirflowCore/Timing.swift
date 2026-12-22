import Foundation

/// A visible record with a monotonic deadline.
public struct Timed<Content: Sendable & Equatable>: Sendable, Equatable {
    /// Original record.
    public let content: Content
    /// Time at which this record disappears.
    public let until: ContinuousClock.Instant
}
