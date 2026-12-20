import FreefallProtocol

/// Progress of a history clear request.
public enum HistoryClearState: Sendable, Equatable {
    /// No request is running and no result is shown.
    case idle
    /// Waiting for the core's answer.
    case clearing
    /// Cleared entries from the latest successful request.
    case cleared(HistorySummary)
    /// The latest request was refused or failed.
    case failed
}
