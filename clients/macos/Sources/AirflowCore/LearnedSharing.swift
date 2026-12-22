/// Progress of a file of learned skills that is written for another person or taken from one.
public enum LearnedSharing: Sendable, Equatable {
    /// Which way the skills go.
    public enum Direction: Sendable, Equatable {
        /// To a file, or from one.
        case exporting, importing
    }

    /// No request is running and no result is shown.
    case idle
    /// Waiting for the core's answer.
    case running(Direction)
    /// Skills the latest file took or added.
    case done(Direction, skills: Int)
    /// The latest file was refused.
    case failed(Direction)

    /// Whether the core has yet to answer.
    public var isRunning: Bool {
        guard case .running = self else { return false }
        return true
    }

    mutating func finish(skills: Int?) {
        guard case .running(let direction) = self, let skills else { return }
        self = .done(direction, skills: skills)
    }

    mutating func fail() {
        guard case .running(let direction) = self else { return }
        self = .failed(direction)
    }
}
