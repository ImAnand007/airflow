/// Local failures distinct from core error messages.
public enum SessionIssue: Sendable, Equatable {
    /// The server disappeared without a goodbye.
    case disconnected
    /// A peer violated the protocol.
    case invalidRecord
}
